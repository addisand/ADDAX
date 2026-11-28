#!/usr/bin/env node
// Explicit physical E2E: local protocol fixtures + real owned Python/Podman jobs.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { execFileSync, spawn } from 'node:child_process';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { ProjectOptimizer } from '../controller.mjs';
import { hash } from '../../scripts/native/contracts.mjs';
import { createHash } from 'node:crypto';

const { values } = parseArgs({ options: { root: { type: 'string' }, image: { type: 'string' }, cpus: { type: 'string' } } });
if (!values.root || !values.image || !values.cpus) throw new Error('Explicit fresh root/image/cpus required');
const root = path.resolve(values.root);
fs.mkdirSync(root, { mode: 0o700, recursive: false });
const fixture = fileURLToPath(new URL('../fixtures/c-project/', import.meta.url));
fs.cpSync(path.join(fixture, 'project'), path.join(root, 'project'), { recursive: true });
fs.cpSync(path.join(fixture, 'oracle'), path.join(root, 'oracle'), { recursive: true });
const git = (...args) => execFileSync('git', ['-c', 'core.hooksPath=/dev/null', '-C', path.join(root, 'project'), ...args], {
  encoding: 'utf8', env: { PATH: '/usr/bin:/bin', LANG: 'C.UTF-8', GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' } }).trim();
git('init', '-q', '-b', 'main'); git('config', 'user.name', 'Synthetic fixture'); git('config', 'user.email', 'fixture@example.invalid');
git('config', 'commit.gpgsign', 'false'); git('add', '.'); git('commit', '-qm', 'frozen distributable C fixture');
const sourceCommit = git('rev-parse', 'HEAD');
const original = fs.readFileSync(path.join(root, 'project/sum.c'), 'utf8');
const header = '/* Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT */\n#include "sum.h"\n';
const goodA = header + 'uint64_t addax_sum(const uint32_t *values, size_t count) {\n uint64_t total=0; size_t i=0;\n for(;i+3<count;i+=4) total+=(uint64_t)values[i]+values[i+1]+values[i+2]+values[i+3];\n for(;i<count;++i)total+=values[i];\n return total;\n}\n';
const goodB = header + 'uint64_t addax_sum(const uint32_t *values, size_t count) {\n uint64_t total=0; while(count--) total+=*values++; return total;\n}\n';
const wrong = header + 'uint64_t addax_sum(const uint32_t *values, size_t count) { (void)values; return count+1; }\n';
const bad = header + 'not valid C source\n';
const wires = [], counts = new Map(); let mode = 'normal';
const models = { openai: 'fixture-openai', anthropic: 'fixture-claude', qwen: 'fixture-qwen' };
const server = http.createServer(async (req, res) => {
  let bytes = ''; for await (const part of req) bytes += part;
  const body = JSON.parse(bytes), provider = req.url.split('/')[1];
  assert.equal(body.model, models[provider]);
  const credential = provider === 'anthropic' ? req.headers['x-api-key'] : req.headers.authorization;
  assert.equal(credential, provider === 'anthropic' ? 'synthetic-anthropic' : `Bearer synthetic-${provider}`);
  const prompt = body.input?.[0]?.content ?? body.messages[0].content;
  const crossover = prompt.includes('genetic crossover');
  const critic = prompt.includes('adversarial critic');
  const key = provider + ':' + (crossover ? 'cross' : critic ? 'critic' : 'generate');
  counts.set(key, (counts.get(key) ?? 0) + 1);
  let text;
  if (mode === 'no-candidates') text = JSON.stringify({ edits: [{ path: 'sum.c', old: original, new: original }] });
  else if (critic) text = JSON.stringify({ score: 6, strengths: ['synthetic fixture'], risks: ['not a live model review'], verdict: 'promising' });
  else if (crossover) text = goodA;
  else {
    const replacement = provider === 'qwen' ? counts.get(key) === 1 ? goodA : wrong : provider === 'openai' ? goodB : bad;
    text = JSON.stringify({ edits: [{ path: 'sum.c', old: original, new: replacement }] });
  }
  wires.push({ provider, kind: crossover ? 'crossover' : critic ? 'critic' : 'structured-generation', model: body.model, inputHash: hash(prompt), source: 'local-protocol-fixture' });
  // Bounded synthetic provider latency makes real child overlap observable;
  // this is not included in any benchmark or claimed provider performance.
  await new Promise(resolve => setTimeout(resolve, 40));
  const usage = { input_tokens: 100, output_tokens: 50 };
  const response = provider === 'openai' ? { model: body.model, status: 'completed', output: [{ type: 'message', role: 'assistant', status: 'completed', content: [{ type: 'output_text', text }] }], usage }
    : provider === 'anthropic' ? { model: body.model, stop_reason: 'end_turn', content: [{ type: 'text', text }], usage }
      : { model: body.model, choices: [{ finish_reason: 'stop', message: { content: text } }], usage: { prompt_tokens: 100, completion_tokens: 50 } };
  res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify(response));
});
const cli = (args, env) => new Promise((resolve, reject) => {
  const child = spawn(process.execPath, [fileURLToPath(new URL('../addax.mjs', import.meta.url)), ...args], {
    env: { PATH: '/usr/bin:/bin', HOME: process.env.HOME, LANG: 'C.UTF-8', ...env }, stdio: ['ignore', 'pipe', 'pipe'] });
  let stdout = '', stderr = ''; child.stdout.on('data', b => { stdout += b; }); child.stderr.on('data', b => { stderr += b; });
  child.once('error', reject); child.once('close', code => { try { resolve({ code, result: JSON.parse(stdout), stderr }); } catch (error) { reject(error); } });
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
try {
  const base = `http://127.0.0.1:${server.address().port}`;
  const limits = { requests: 20, maxOutputTokens: 8192, totalOutputTokens: 163840, maxInputBytes: 1000000, maxResponseBytes: 100000, timeoutMs: 10000 };
  const routes = Object.entries(models).map(([id, model]) => ({ id, model, kind: id === 'openai' ? 'openai-responses' : id === 'anthropic' ? 'anthropic-messages' : 'qwen-chat',
    baseUrl: base + '/' + id + '/v1', credentialEnv: 'FIXTURE_' + id.toUpperCase(), ...(id === 'anthropic' ? { apiVersion: '2026-10-21' } : {}), limits }));
  const env = { FIXTURE_OPENAI: 'synthetic-openai', FIXTURE_ANTHROPIC: 'synthetic-anthropic', FIXTURE_QWEN: 'synthetic-qwen' };
  const oracleFiles = Object.fromEntries(fs.readdirSync(path.join(root, 'oracle')).sort().map(name => [name,
    createHash('sha256').update(fs.readFileSync(path.join(root, 'oracle', name))).digest('hex')]));
  const config = { schema: 1, repo: path.join(root, 'project'), sourceCommit, state: path.join(root, 'state'), worktrees: path.join(root, 'jobs'),
    oracle: path.join(root, 'oracle'), evaluator: { schema: 2, oracle_sha256: hash(oracleFiles),
      build: [['/usr/bin/python3', '-I', '-S', '/oracle/build.py']], tests: [['/workspace/addax-test']], warmup: [['/workspace/addax-bench']],
      benchmarks: [['/workspace/addax-bench']], artifacts: ['addax-bench'], objectives: [{ metric: 'wall_seconds_median', goal: 'min' }],
      build_timeout: 30, test_timeout: 30, benchmark_timeout: 30 },
    allowedPaths: ['sum.c'], sandbox: { imageId: values.image, cpus: values.cpus.split(',').map(Number) }, routes,
    roles: { generators: ['qwen', 'openai', 'anthropic'], critic: 'anthropic', crossover: 'anthropic' },
    goal: 'Make this faster while preserving every result', seeds: ['sum.c'], source: 'sum.c', candidates: 4, repeats: 2, compareRepeats: 31,
    maxConcurrent: 3, providerCallsAuthorized: true, compiler: { population: 2, generations: 1, repeats: 1, seed: 68 } };
  const optimizer = new ProjectOptimizer(config, { env });
  const readiness = await optimizer.doctor(); assert.equal(readiness.ready, true, JSON.stringify(readiness));
  assert.ok(!fs.existsSync(config.state), 'doctor must not create state/worktrees');
  const report = await optimizer.optimize();
  fs.writeFileSync(path.join(root, 'integration-report.json'), JSON.stringify(report, null, 2) + '\n');
  assert.equal(report.status, 'review-required', JSON.stringify(report));
  assert.equal(report.accepted_candidates, 0); assert.equal(report.optimization_success, false);
  assert.equal(report.generated_candidates, 5); assert.equal(report.valid_candidates, 3);
  assert.equal(report.comparison.repeats, 31); assert.equal(report.comparison.baseline_samples.length, 31);
  assert.deepEqual(new Set(wires.map(w => w.provider)), new Set(['openai', 'anthropic', 'qwen']));
  const statuses = report.archive.history.candidates.map(c => c.status);
  assert.ok(statuses.includes('build_failed') && statuses.includes('test_failed'));
  const cross = report.archive.history.candidates.find(c => c.parents.length === 2);
  assert.ok(cross, 'crossover must retain both real parent identities');
  const generated = report.stages.flatMap(s => s.records ?? []).filter(r => r.id.startsWith('generate-') && r.attempt);
  assert.equal(new Set(generated.map(r => r.attempt.pid)).size, 4, 'generation must use distinct owned Python CPU processes');
  const overlap = generated.some((a, i) => generated.slice(i + 1).some(b => {
    const startA = BigInt(a.attempt.started_ns), startB = BigInt(b.attempt.started_ns), endA = BigInt(a.attempt.finished_ns), endB = BigInt(b.attempt.finished_ns);
    return (startA > startB ? startA : startB) < (endA < endB ? endA : endB);
  }));
  assert.ok(overlap, 'actual Python child lifetimes must overlap');
  assert.equal(git('rev-parse', 'HEAD'), sourceCommit); assert.equal(git('status', '--porcelain'), '');
  assert.ok(!fs.existsSync(path.join(config.state, 'RUN_LOCK.json')));
  const before = wires.length;
  const missing = new ProjectOptimizer({ ...config, state: path.join(root, 'missing-auth-state') }, { env: {} });
  assert.equal((await missing.optimize()).status, 'blocked'); assert.equal(wires.length, before);
  assert.ok(!fs.existsSync(path.join(root, 'missing-auth-state')));
  mode = 'no-candidates';
  const { compiler, ...withoutCompiler } = config;
  const emptyConfig = { ...withoutCompiler, state: path.join(root, 'empty-state'), candidates: 1 };
  const plan = path.join(root, 'cli-plan.json'); fs.writeFileSync(plan, JSON.stringify(emptyConfig), { mode: 0o600 });
  const preflight = await cli(['doctor', '--config', plan], env);
  assert.equal(preflight.code, 0); assert.equal(preflight.result.ready, true); assert.ok(!fs.existsSync(emptyConfig.state));
  const cliRun = await cli(['optimise-project', '--config', plan], env);
  assert.equal(cliRun.code, 2); assert.equal(cliRun.result.status, 'no-success');
  const reportFile = fs.readdirSync(emptyConfig.state).find(name => name.startsWith('report-'));
  const zero = JSON.parse(fs.readFileSync(path.join(emptyConfig.state, reportFile), 'utf8'));
  fs.writeFileSync(path.join(root, 'zero-candidate-report.json'), JSON.stringify(zero, null, 2) + '\n');
  assert.equal(zero.status, 'no-success'); assert.equal(zero.generated_candidates, 0); assert.equal(zero.optimization_success, false);
  const summary = { passed: true, actual_rootless_C_workflow: true, synthetic_distributable_fixture: true,
    three_protocols: [...new Set(wires.map(w => w.provider))], live_provider_claim: false,
    generated: report.generated_candidates, valid: report.valid_candidates, accepted: 0, paired_samples: 31,
    python_children: generated.map(r => ({ pid: r.attempt.pid, started_ns: r.attempt.started_ns, finished_ns: r.attempt.finished_ns })),
    overlap, source_head_unchanged: true, build_and_test_rejections_retained: true, zero_candidate_run_fails: true,
    missing_auth_blocks_before_state: true, actual_cli_doctor_and_optimise_project: true, wireEvidence: wires };
  fs.writeFileSync(path.join(root, 'integration-summary.json'), JSON.stringify(summary, null, 2) + '\n');
  console.log(JSON.stringify(summary, null, 2));
} finally {
  server.closeAllConnections(); await new Promise(resolve => server.close(resolve));
}
