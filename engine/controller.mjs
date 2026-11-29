// Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { ExecutorRegistry } from '../scripts/native/executors.mjs';
import { Coordinator, ResourcePool } from '../scripts/native/coordinator.mjs';
import { snapshot, hash, keys, integer, fail } from '../scripts/native/contracts.mjs';
import { runPythonJob } from './node-bridge.mjs';
import { verifyEngine } from './admission.mjs';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
let activeEngine = null;

export function validateConfig(raw) {
  keys(raw, ['schema', 'repo', 'sourceCommit', 'state', 'worktrees', 'oracle', 'evaluator', 'allowedPaths', 'sandbox', 'routes', 'roles',
    'goal', 'seeds', 'source', 'candidates', 'repeats', 'compareRepeats', 'maxConcurrent', 'providerCallsAuthorized', 'compiler', 'contextBudgetChars']);
  if (raw.schema !== 1 || raw.providerCallsAuthorized !== true || typeof raw.goal !== 'string' || raw.goal.length < 1 || raw.goal.length > 500) fail('invalid_engine_plan');
  for (const name of ['repo', 'state', 'worktrees', 'oracle']) if (typeof raw[name] !== 'string' || !path.isAbsolute(raw[name]) || path.parse(raw[name]).root === raw[name]) fail('explicit_engine_paths_required');
  if (!/^[a-f0-9]{40,64}$/.test(raw.sourceCommit ?? '') || !Array.isArray(raw.allowedPaths) || !raw.allowedPaths.length
      || !Array.isArray(raw.seeds) || typeof raw.source !== 'string') fail('invalid_source_binding');
  for (const value of [...raw.allowedPaths, ...raw.seeds, raw.source]) {
    if (typeof value !== 'string' || !value || path.isAbsolute(value) || value.split('/').includes('..') || /[\x00-\x1f\\]/.test(value)) fail('invalid_source_scope');
  }
  const contextBudgetChars = integer(raw.contextBudgetChars === undefined ? 800000 : raw.contextBudgetChars, 1, 800000);
  integer(raw.seeds.length, 0, 64);
  keys(raw.sandbox, ['imageId', 'cpus']);
  if (!/^(?:sha256:)?[a-f0-9]{64}$/.test(raw.sandbox.imageId ?? '') || !Array.isArray(raw.sandbox.cpus) || !raw.sandbox.cpus.length || raw.sandbox.cpus.length > 4) fail('invalid_sandbox_binding');
  raw.sandbox.cpus.forEach(n => integer(n, 0, 65535));
  keys(raw.roles, ['generators', 'critic', 'crossover']);
  if (!Array.isArray(raw.roles.generators) || !raw.roles.generators.length || raw.roles.generators.length > 3
      || [...raw.roles.generators, raw.roles.critic, raw.roles.crossover].some(x => typeof x !== 'string')) fail('invalid_portfolio');
  integer(raw.candidates, 1, 8); integer(raw.repeats, 1, 30); integer(raw.compareRepeats, 5, 101); integer(raw.maxConcurrent, 1, 8);
  if (raw.compiler) {
    keys(raw.compiler, ['population', 'generations', 'repeats', 'seed']);
    integer(raw.compiler.population, 1, 24); integer(raw.compiler.generations, 1, 32); integer(raw.compiler.repeats, 1, 20); integer(raw.compiler.seed, 0, 2147483647);
  }
  const repo = fs.realpathSync(raw.repo);
  const oracle = fs.realpathSync(raw.oracle);
  for (const value of [raw.state, raw.worktrees]) {
    const resolved = path.resolve(value);
    if (resolved === os.homedir() || [repo, oracle, ROOT].some(root => resolved === root || resolved.startsWith(root + path.sep))) fail('unsafe_state_location');
  }
  return snapshot({ ...raw, contextBudgetChars, repo, oracle });
}

async function readOnlyDoctor(config) {
  return new Promise(resolve => {
    const child = spawn('/usr/bin/python3', ['-B', '-I', '-S', path.join(ROOT, 'doctor.py')], { stdio: ['pipe', 'pipe', 'pipe'],
      env: { PATH: '/usr/bin:/bin', LANG: 'C.UTF-8', HOME: os.homedir(), XDG_RUNTIME_DIR: `/run/user/${process.getuid()}` } });
    let out = '', size = 0; const timer = setTimeout(() => child.kill('SIGTERM'), 45000);
    child.stdout.on('data', chunk => { size += chunk.length; if (size > 100000) child.kill('SIGTERM'); else out += chunk; });
    child.stderr.resume();
    child.once('error', () => {});
    child.once('close', code => { clearTimeout(timer); try { resolve(code === 0 ? JSON.parse(out) : { ready: false, reason: 'doctor-process-failed' }); }
      catch { resolve({ ready: false, reason: 'doctor-protocol-failed' }); } });
    child.stdin.on('error', () => {}); child.stdin.end(JSON.stringify(config));
  });
}

function privateRoot(value) {
  const target = path.resolve(value);
  const parts = target.split(path.sep).filter(Boolean); let current = path.parse(target).root;
  for (const part of parts) {
    current = path.join(current, part);
    try { if (fs.lstatSync(current).isSymbolicLink()) fail('symlinked_state_root'); } catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  fs.mkdirSync(target, { recursive: true, mode: 0o700 });
  const st = fs.statSync(target);
  if (st.uid !== process.getuid() || (st.mode & 0o077)) fail('state_must_be_private');
  return target;
}

export class ProjectOptimizer {
  #config; #registry; #pool; #resourceKeys; #evidence = []; #controls = []; #activeRunId = null;
  get config() { return this.#config; }
  get controls() { return [...this.#controls]; }
  constructor(raw, { env = process.env, bridges = {} } = {}) {
    this.#config = validateConfig(raw);
    this.#registry = new ExecutorRegistry(this.#config.routes, { env, bridges });
    this.#evidence = [];
    this.#controls = [];
    const routeIds = new Set(this.#config.routes.map(r => r.id));
    for (const id of [...this.#config.roles.generators, this.#config.roles.critic, this.#config.roles.crossover]) if (!routeIds.has(id)) fail('unknown_portfolio_route');
    this.#resourceKeys = new Map(this.#config.routes.map(r => [r.id, 'model:' + hash([r.kind, r.model, r.baseUrl ?? 'host-mediated']).slice(0, 24)]));
    this.#pool = new ResourcePool(Object.fromEntries([...this.#resourceKeys.values()].map(key => [key, 1])));
  }
  role(id) { return { route: id, model: this.#registry.doctor(id).model }; }
  pythonConfig(jobRoot, coder) {
    const c = this.#config;
    return { state: c.state, repo: c.repo, worktrees: path.join(jobRoot, 'worktrees'), base_commit: c.sourceCommit,
      evaluator: c.evaluator, allowed_paths: c.allowedPaths, oracle: c.oracle, image_id: c.sandbox.imageId,
      cpus: c.sandbox.cpus, context_budget_chars: c.contextBudgetChars, context_seeds: c.seeds, context_required_sources: [...new Set([c.source, ...c.seeds])].sort(), owner: 'job-' + randomUUID(), roles: { coder: this.role(coder), critic: this.role(c.roles.critic) } };
  }
  async doctor() {
    const admission = verifyEngine();
    if (!admission.ready) return snapshot({ ready: false, admission, providerCalls: 0 });
    const c = this.#config;
    const routeIds = [...new Set([...c.roles.generators, c.roles.critic, c.roles.crossover])];
    const routes = routeIds.map(id => this.#registry.doctor(id));
    const config = this.pythonConfig('/unused-preflight-only', c.roles.generators[0]);
    const local = await readOnlyDoctor(config);
    const locked = fs.existsSync(path.join(c.state, 'RUN_LOCK.json'));
    return snapshot({ ready: local.ready && routes.every(r => r.available) && !locked, local, routes, locked,
      auth: 'credential/callback presence only; live route authorization is not demonstrated', liveCanaries: false });
  }
  async #stage(jobs, signal) {
    const tasks = jobs.map(job => {
      const jobRoot = path.join(this.#config.worktrees, job.id + '-' + randomUUID());
      privateRoot(jobRoot);
      const config = this.pythonConfig(jobRoot, job.route ?? this.#config.roles.generators[0]);
      const input = snapshot({ config, operation: job.operation, args: job.args });
      const descriptorPath = path.join(jobRoot, 'job.json');
      const descriptor = { taskId: job.id, owner: config.owner, inputHash: hash(input), operation: job.operation,
        sourceCommit: config.base_commit, evaluatorHash: hash(config.evaluator), workspaceRoot: config.worktrees, pid: null };
      fs.writeFileSync(descriptorPath, JSON.stringify(descriptor, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
      return { id: job.id, deps: [], input, inputHash: hash(input), writes: true, worktree: jobRoot,
        resources: job.route ? { [this.#resourceKeys.get(job.route)]: 1 } : {}, benchmark: Boolean(job.benchmark), timeoutMs: 300000,
        run: context => runPythonJob(context.input, { registry: this.#registry, signal: context.signal, onEvidence: item => this.#evidence.push(item),
          onSpawn: pid => { fs.writeFileSync(descriptorPath, JSON.stringify({ ...descriptor, pid }, null, 2) + '\n', { mode: 0o600 }); } }) };
    });
    const controller = new Coordinator(tasks, { pool: this.#pool, maxConcurrent: this.#config.maxConcurrent }).start();
    this.#controls.push(controller);
    const cancel = () => tasks.forEach(task => controller.cancel(task.id));
    signal?.addEventListener('abort', cancel, { once: true }); if (signal?.aborted) cancel();
    let timer;
    const draining = new Promise(resolve => { timer = setInterval(() => {
      const state = controller.snapshot(); if (state.draining.length) resolve({ draining: true, state });
    }, 10); });
    const outcome = await Promise.race([controller.done.then(state => ({ draining: false, state })), draining]);
    clearInterval(timer); signal?.removeEventListener('abort', cancel);
    if (outcome.draining) return outcome;
    // Values stay private; coordinator snapshots intentionally expose hashes only.
    const records = outcome.state.tasks.map(task => ({ id: task.id, state: task.state, inputHash: task.inputHash,
      attemptOwner: tasks.find(t => t.id === task.id).input.config.owner }));
    for (const record of records) {
      const file = path.join(this.#config.state, 'attempts', record.attemptOwner + '.json');
      record.attempt = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
    }
    return { draining: false, records, events: outcome.state.events };
  }
  async optimize({ signal } = {}) {
    if (activeEngine) fail('engine_controller_busy');
    activeEngine = this;
    try { return await this.#runProject({ signal }); }
    finally {
      if (!this.#controls.some(control => control.snapshot().tasks.some(t => ['pending', 'running', 'draining'].includes(t.state)))) activeEngine = null;
    }
  }
  releaseDrainedRun() {
    if (activeEngine !== this || !this.#activeRunId || this.#pool.inspect().active
        || this.#controls.some(control => control.snapshot().tasks.some(t => ['pending', 'running', 'draining'].includes(t.state)))) return false;
    const lock = path.join(this.#config.state, 'RUN_LOCK.json');
    if (JSON.parse(fs.readFileSync(lock, 'utf8')).runId !== this.#activeRunId) return false;
    fs.unlinkSync(lock); activeEngine = null; return true;
  }
  async #runProject({ signal } = {}) {
    const readiness = await this.doctor(); if (!readiness.ready) return { status: 'blocked', readiness, optimization_success: false };
    const c = this.#config;
    if (fs.existsSync(c.state) && fs.readdirSync(c.state).length && !fs.existsSync(path.join(c.state, 'STATE_BINDING.json'))) fail('unowned_nonempty_state');
    privateRoot(c.state); privateRoot(c.worktrees);
    const lock = path.join(c.state, 'RUN_LOCK.json');
    const runId = randomUUID();
    this.#activeRunId = runId;
    fs.writeFileSync(lock, JSON.stringify({ runId, planHash: hash(c) }), { flag: 'wx', mode: 0o600 });
    const stages = [], candidates = []; let baseline = null, uncertain = false;
    const stage = async jobs => { const result = await this.#stage(jobs, signal); stages.push(result); if (result.draining) { uncertain = true; throw new Error('drain-required'); } return result; };
    const resultOf = record => record?.attempt?.result;
    try {
      const base = await stage([{ id: 'baseline', operation: 'baseline', args: {} }]);
      baseline = resultOf(base.records[0])?.candidate_id;
      if (!baseline) throw new Error('baseline-unavailable');
      const baselineEval = await stage([{ id: 'baseline-evaluation', operation: 'evaluate', args: { candidate: baseline, repeats: c.repeats }, benchmark: true }]);
      if (resultOf(baselineEval.records[0])?.status !== 'succeeded') throw new Error('baseline-gate-failed');
      const generated = await stage(Array.from({ length: c.candidates }, (_, i) => ({ id: 'generate-' + i, operation: 'generate',
        route: c.roles.generators[i % c.roles.generators.length], args: { goal: c.goal, seeds: c.seeds, budget_chars: c.contextBudgetChars, parents: [baseline] } })));
      for (const record of generated.records) { const result = resultOf(record); if (result?.candidate_id) candidates.push(result.candidate_id); }
      const evaluated = candidates.length ? await stage(candidates.map((id, i) => ({ id: 'evaluate-' + i, operation: 'evaluate', args: { candidate: id, repeats: c.repeats }, benchmark: true }))) : { records: [] };
      const valid = evaluated.records.filter(r => resultOf(r)?.status === 'succeeded').map(r => resultOf(r).candidate_id);
      if (valid.length >= 2) {
        const crossed = await stage([{ id: 'crossover', operation: 'crossover', route: c.roles.crossover, args: { source: c.source, parents: valid.slice(0, 4), goal: c.goal } }]);
        const id = resultOf(crossed.records[0])?.candidate_id;
        if (id) { candidates.push(id); const checked = await stage([{ id: 'evaluate-crossover', operation: 'evaluate', args: { candidate: id, repeats: c.repeats }, benchmark: true }]);
          if (resultOf(checked.records[0])?.status === 'succeeded') valid.push(id); }
      }
      if (valid.length) await stage([{ id: 'critic', operation: 'critic', route: c.roles.critic, args: { source: c.source, candidate: valid[0], goal: c.goal } }]);
      if (c.compiler) await stage([{ id: 'compiler', operation: 'compiler', args: c.compiler, benchmark: true }]);
      const paired = valid.length ? await stage([{ id: 'paired-comparison', operation: 'compare', args: { baseline, candidate: valid[0], repeats: c.compareRepeats }, benchmark: true }]) : null;
      const history = await stage([{ id: 'history', operation: 'history', args: {} }]);
      const report = { status: valid.length ? 'review-required' : 'no-success', runId, planHash: hash(c), baseline,
        generated_candidates: candidates.length, valid_candidates: valid.length, accepted_candidates: 0,
        optimization_success: false, promotion: 'lead-review-required',
        comparison: paired ? resultOf(paired.records[0]) : null, archive: resultOf(history.records[0]),
        providerEvidence: this.#evidence, stages };
      fs.writeFileSync(path.join(c.state, 'report-' + runId + '.json'), JSON.stringify(report, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
      return report;
    } catch (error) {
      const report = { status: uncertain ? 'draining' : 'failed', runId, planHash: hash(c), optimization_success: false,
        lockRetained: uncertain, stages, error: error.message === 'drain-required' ? 'drain-required' : 'engine-stage-failed' };
      fs.writeFileSync(path.join(c.state, 'report-' + runId + '.json'), JSON.stringify(report, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
      return report;
    } finally {
      if (!uncertain && JSON.parse(fs.readFileSync(lock, 'utf8')).runId === runId) fs.unlinkSync(lock);
    }
  }
}
