import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { verifyEngine, admitCompositeEngine } from '../admission.mjs';
import { validateConfig, ProjectOptimizer } from '../controller.mjs';
import { runPythonJob } from '../node-bridge.mjs';

const ROOT = fileURLToPath(new URL('../', import.meta.url));
function directory(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'addax-engine-control-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}
async function until(predicate) {
  const deadline = performance.now() + 3000;
  while (!predicate()) { if (performance.now() > deadline) throw new Error('fixture readiness timeout'); await new Promise(resolve => setTimeout(resolve, 2)); }
}

test('exact composite lineage and complete source inventory admit; mutation/missing/runtime additions reject', t => {
  assert.equal(admitCompositeEngine().engineId, 'addax-composite-20260916');
  const root = path.join(directory(t), 'engine'); fs.cpSync(ROOT, root, { recursive: true, filter: p => !p.includes('__pycache__') });
  const boundary = JSON.parse(fs.readFileSync(path.join(ROOT, 'BOUNDARY_PINS.json'), 'utf8'));
  for (const rel of Object.keys(boundary.files)) {
    const target = path.join(path.dirname(root), rel); fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.copyFileSync(path.join(path.dirname(ROOT.slice(0, -1)), rel), target);
  }
  assert.equal(verifyEngine(root).ready, true);
  const file = path.join(root, 'addax_optimizer/compiler_autotune.py');
  const before = fs.readFileSync(file); fs.appendFileSync(file, '\n# changed\n');
  assert.equal(verifyEngine(root).ready, false); fs.writeFileSync(file, before);
  fs.writeFileSync(path.join(root, 'json.py'), 'throw away startup shadow'); assert.equal(verifyEngine(root).ready, false);
  fs.unlinkSync(path.join(root, 'json.py'));
  const native = path.join(root, 'addax_optimizer/evo_goal.cpython-313-x86_64-linux-gnu.so');
  fs.writeFileSync(native, 'unreviewed native shadow'); assert.equal(verifyEngine(root).ready, false);
  assert.throws(() => admitCompositeEngine({ root }), e => e.code === 'engine_provenance_unbound');
  fs.unlinkSync(native); fs.unlinkSync(file); assert.equal(verifyEngine(root).ready, false);
  assert.throws(() => admitCompositeEngine({ root }), e => e.code === 'engine_provenance_unbound');
});

function plan(t) {
  const root = directory(t); for (const name of ['project', 'oracle']) fs.mkdirSync(path.join(root, name));
  fs.writeFileSync(path.join(root, 'oracle/check.py'), 'synthetic oracle');
  return { schema: 1, repo: path.join(root, 'project'), oracle: path.join(root, 'oracle'), state: path.join(root, 'state'), worktrees: path.join(root, 'jobs'),
    sourceCommit: '1'.repeat(40), allowedPaths: ['sum.c'], evaluator: {}, sandbox: { imageId: '0'.repeat(64), cpus: [0] },
    routes: [{ id: 'local', kind: 'qwen-chat', model: 'fixture', baseUrl: 'http://127.0.0.1:1/v1', credentialEnv: null,
      limits: { requests: 1, maxOutputTokens: 32, totalOutputTokens: 32, maxInputBytes: 1000, maxResponseBytes: 1000, timeoutMs: 10 } }],
    roles: { generators: ['local'], critic: 'local', crossover: 'local' }, goal: 'faster', seeds: ['sum.c'], source: 'sum.c', candidates: 1,
    repeats: 1, compareRepeats: 5, maxConcurrent: 1, providerCallsAuthorized: true };
}

test('immutable plan and strict path/authority fields prevent candidate control of execution', t => {
  const config = plan(t), validated = validateConfig(config);
  assert.ok(Object.isFrozen(validated) && Object.isFrozen(validated.roles));
  assert.throws(() => validateConfig({ ...config, command: 'arbitrary' }), e => e.code === 'invalid_shape');
  assert.throws(() => validateConfig({ ...config, providerCallsAuthorized: false }), e => e.code === 'invalid_engine_plan');
  assert.throws(() => validateConfig({ ...config, state: config.repo }), e => e.code === 'unsafe_state_location');
  const optimizer = new ProjectOptimizer(config, { env: {} });
  assert.throws(() => { optimizer.config = { ...config, sourceCommit: '2'.repeat(40) }; });
  assert.equal(optimizer.config.sourceCommit, config.sourceCommit);
});

test('missing sandbox/evaluator blocks before state/worktree creation and provider requests', async t => {
  const config = plan(t), optimizer = new ProjectOptimizer(config, { env: {} });
  const result = await optimizer.optimize();
  assert.equal(result.status, 'blocked'); assert.equal(result.optimization_success, false);
  assert.ok(!fs.existsSync(config.state) && !fs.existsSync(config.worktrees));
});

test('owned Python transport cancellation waits for its result and never signals a foreign process', async t => {
  const root = directory(t), ready = path.join(root, 'ready'), executable = path.join(root, 'fixture-python');
  fs.writeFileSync(executable, `#!/usr/bin/env -S /usr/bin/python3 -I -S\nimport sys,signal,json,time\nfrom pathlib import Path\nsys.stdin.readline()\ndef stop(*_):\n print(json.dumps({'type':'result','status':'cancelled','draining':False}),flush=True)\n raise SystemExit(0)\nsignal.signal(signal.SIGTERM,stop)\nPath(${JSON.stringify(ready)}).write_text('ready')\nwhile True: time.sleep(.1)\n`, { mode: 0o700 });
  const foreign = spawn('/usr/bin/python3', ['-I', '-S', '-c', 'import time;time.sleep(30)'], { stdio: 'ignore' });
  await new Promise((resolve, reject) => { foreign.once('spawn', resolve); foreign.once('error', reject); });
  t.after(() => foreign.kill('SIGTERM'));
  const controller = new AbortController(); let ownedPid;
  const promise = runPythonJob({ operation: 'history', config: { roles: {} }, args: {} }, { python: executable, signal: controller.signal, onSpawn: pid => { ownedPid = pid; } });
  await until(() => fs.existsSync(ready)); controller.abort();
  const result = await promise;
  assert.equal(result.status, 'cancelled'); assert.equal(result.draining, false); assert.equal(result.evidence.pid, ownedPid);
  assert.doesNotThrow(() => process.kill(foreign.pid, 0));
});

test('malformed owned-child protocol reports draining instead of assuming cleanup', async t => {
  const root = directory(t), executable = path.join(root, 'fixture-python');
  fs.writeFileSync(executable, '#!/usr/bin/env -S /usr/bin/python3 -I -S\nimport sys,time\nsys.stdin.readline()\nprint("not JSON",flush=True)\ntime.sleep(30)\n', { mode: 0o700 });
  const result = await runPythonJob({ operation: 'history', config: { roles: {} }, args: {} }, { python: executable });
  assert.equal(result.status, 'failed'); assert.equal(result.draining, true); assert.equal(result.evidence.protocolValid, false);
});
