import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { Coordinator, ResourcePool } from '../scripts/native/coordinator.mjs';
import { hash } from '../scripts/native/contracts.mjs';
import { selected } from '../scripts/release.mjs';

function dirs(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'addax-coordinator-')));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const a = path.join(root, 'a'), b = path.join(root, 'b'); fs.mkdirSync(a); fs.mkdirSync(b);
  return { root, a, b };
}
function task(id, run, options = {}) {
  const input = { synthetic: id };
  return { id, deps: [], input, inputHash: hash(input), writes: false, resources: {}, benchmark: false, timeoutMs: 2000, run, ...options };
}
async function until(predicate) {
  const end = performance.now() + 2000;
  while (!predicate()) { if (performance.now() > end) throw new Error('fixture readiness timeout'); await new Promise(resolve => setTimeout(resolve, 2)); }
}
const CHILD = `const fs=require('node:fs');const file=process.argv[1];
console.log(JSON.stringify({phase:'start',at:Date.now(),pid:process.pid}));
fs.writeFileSync(file,'synthetic child write');
setTimeout(()=>{console.log(JSON.stringify({phase:'end',at:Date.now(),pid:process.pid}));},150);`;
function childJob(file, windows) {
  return async ({ signal }) => {
    if (signal.aborted) return { status: 'cancelled' };
    const child = spawn(process.execPath, ['-e', CHILD, file], { stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '', stderr = '';
    child.stdout.on('data', chunk => { stdout += chunk; }); child.stderr.on('data', chunk => { stderr += chunk; });
    const stop = () => child.kill('SIGTERM'); signal.addEventListener('abort', stop, { once: true });
    const code = await new Promise((resolve, reject) => { child.on('error', reject); child.on('exit', resolve); });
    signal.removeEventListener('abort', stop);
    if (signal.aborted) return { status: 'cancelled' };
    assert.equal(code, 0, stderr);
    const rows = stdout.trim().split('\n').map(line => JSON.parse(line));
    assert.equal(rows.length, 2); assert.equal(rows[0].pid, rows[1].pid);
    const window = { start: rows[0].at, end: rows[1].at, pid: rows[0].pid }; windows.push(window);
    return { status: 'completed', value: window };
  };
}
const overlaps = (a, b) => Math.max(a.start, b.start) < Math.min(a.end, b.end);

test('two disjoint writer tasks actually overlap in bounded child processes', async t => {
  const d = dirs(t), windows = [], pool = new ResourcePool({ cpu: 2 });
  const tasks = [task('one', childJob(path.join(d.a, 'out'), windows), { writes: true, worktree: d.a, resources: { cpu: 1 } }),
    task('two', childJob(path.join(d.b, 'out'), windows), { writes: true, worktree: d.b, resources: { cpu: 1 } })];
  const result = await new Coordinator(tasks, { pool }).start().done;
  assert.ok(result.tasks.every(x => x.state === 'succeeded')); assert.equal(windows.length, 2); assert.ok(overlaps(...windows), JSON.stringify(windows));
  assert.notEqual(windows[0].pid, windows[1].pid); assert.equal(pool.inspect().active, 0);
  t.diagnostic(JSON.stringify({ proof: 'disjoint-child-overlap', windows }));
});

test('same/aliased and ancestor writers serialize; model slots bound otherwise-disjoint work', async t => {
  const d = dirs(t), alias = path.join(d.root, 'alias'); fs.symlinkSync(d.a, alias);
  for (const mode of ['same', 'ancestor', 'model']) {
    const windows = [], pool = new ResourcePool({ model: 1 });
    const second = mode === 'same' ? alias : mode === 'ancestor' ? d.root : d.b;
    const resources = mode === 'model' ? { model: 1 } : {};
    const result = await new Coordinator([
      task('one', childJob(path.join(d.a, 'out'), windows), { writes: true, worktree: d.a, resources }),
      task('two', childJob(path.join(d.b, 'out'), windows), { writes: true, worktree: second, resources }),
    ], { pool }).start().done;
    assert.ok(result.tasks.every(x => x.state === 'succeeded')); assert.ok(!overlaps(...windows), JSON.stringify({ mode, windows }));
    t.diagnostic(JSON.stringify({ proof: 'serialized', mode, windows }));
  }
});

test('benchmark lease excludes every participating job including jobs without named resources', async t => {
  const d = dirs(t), windows = [], benchmark = [], pool = new ResourcePool();
  const result = await new Coordinator([
    task('one', childJob(path.join(d.a, 'a'), windows)),
    task('benchmark', childJob(path.join(d.a, 'bench'), benchmark), { benchmark: true }),
    task('two', childJob(path.join(d.b, 'b'), windows)),
  ], { pool }).start().done;
  assert.ok(result.tasks.every(x => x.state === 'succeeded')); assert.equal(benchmark.length, 1);
  assert.ok(windows.every(w => !overlaps(w, benchmark[0]))); assert.equal(pool.inspect().active, 0);
  t.diagnostic(JSON.stringify({ proof: 'benchmark-exclusion', windows, benchmark }));
});

test('filesystem-root writers are rejected and queued alias replacement fails before dispatch', async t => {
  const d = dirs(t), alias = path.join(d.root, 'queued-alias'); fs.symlinkSync(d.a, alias);
  const filesystemRoot = path.parse(d.root).root;
  assert.throws(() => new Coordinator([task('root', async () => {}, { writes: true, worktree: filesystemRoot })]), e => e.code === 'root_writer_scope');
  const rootAlias = path.join(d.root, 'root-alias'); fs.symlinkSync(filesystemRoot, rootAlias);
  assert.throws(() => new Coordinator([task('root', async () => {}, { writes: true, worktree: rootAlias })]), e => e.code === 'root_writer_scope');
  let release, began = false, aliasRan = false;
  const pool = new ResourcePool({ model: 1 });
  const run = new Coordinator([
    task('gate', () => new Promise(resolve => { began = true; release = () => resolve({ status: 'completed' }); }), { resources: { model: 1 } }),
    task('alias', async () => { aliasRan = true; return { status: 'completed' }; }, { writes: true, worktree: alias, resources: { model: 1 } }),
    task('dependent', async () => { throw new Error('must not run'); }, { deps: ['alias'] }),
  ], { pool }).start();
  await until(() => began); assert.equal(run.snapshot().tasks[1].state, 'pending');
  fs.unlinkSync(alias); fs.symlinkSync(d.b, alias); release();
  const result = await run.done; assert.equal(aliasRan, false);
  assert.deepEqual(result.tasks.map(x => x.state), ['succeeded', 'failed', 'blocked']); assert.equal(pool.inspect().active, 0);
});

test('shared pool coordinates separate controllers and failure releases only owned resources', async t => {
  const d = dirs(t), windows = [], pool = new ResourcePool({ cpu: 1, foreign: 1 });
  const foreign = pool.acquire('foreign-owner', { writer: null, resources: { foreign: 1 }, benchmark: false });
  assert.equal(pool.release('wrong-owner', foreign), false);
  let childRan = false;
  const failed = new Coordinator([task('failed', async () => { throw new Error('private failure detail'); }, { resources: { cpu: 1 } }),
    task('dependent', async () => { childRan = true; return { status: 'completed' }; }, { deps: ['failed'] })], { pool }).start();
  const other = new Coordinator([task('other', childJob(path.join(d.a, 'out'), windows), { resources: { cpu: 1 } })], { pool }).start();
  const result = await failed.done; await other.done;
  assert.equal(childRan, false); assert.deepEqual(result.tasks.map(x => x.state), ['failed', 'blocked']);
  assert.ok(!JSON.stringify(result).includes('private failure detail')); assert.equal(pool.inspect().active, 1);
  assert.equal(pool.release('foreign-owner', foreign), true); assert.equal(pool.inspect().active, 0);
});

test('immutable hashes gate admission and accepted dependencies pass frozen outputs', async () => {
  const original = { nested: { value: 'original' } }; let seen;
  const first = task('first', async ({ input }) => { seen = input; assert.throws(() => { input.nested.value = 'mutation'; }); return { status: 'completed', value: input }; },
    { input: original, inputHash: hash(original) });
  const second = task('second', async ({ dependencies }) => {
    assert.ok(Object.isFrozen(dependencies.first.value));
    assert.equal(dependencies.first.value.value.nested.value, 'original');
    assert.equal(dependencies.first.valueHash, hash(dependencies.first.value)); return { status: 'completed' };
  }, { deps: ['first'] });
  const coordinator = new Coordinator([first, second]); original.nested.value = 'changed outside';
  const result = await coordinator.start().done;
  assert.equal(seen.nested.value, 'original'); assert.ok(result.tasks.every(t => t.state === 'succeeded'));
  assert.throws(() => new Coordinator([task('bad', async () => {}, { inputHash: '0'.repeat(64) })]), e => e.code === 'input_hash_mismatch');
  assert.throws(() => new Coordinator([task('a', async () => {}, { deps: ['missing'] })]), e => e.code === 'missing_dependency');
  assert.throws(() => new Coordinator([task('a', async () => {}, { deps: ['b'] }), task('b', async () => {}, { deps: ['a'] })]), e => e.code === 'dependency_cycle');
});

test('cancellation retains draining leases until authenticated acknowledgment and never kills foreign PID', async t => {
  const foreign = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore' });
  await new Promise((resolve, reject) => { foreign.once('spawn', resolve); foreign.once('error', reject); });
  t.after(() => { foreign.kill('SIGTERM'); });
  let began = false, waitingBegan = false;
  const pool = new ResourcePool({ model: 1 });
  const c = new Coordinator([
    task('cancel', async ({ signal }) => { began = true; await new Promise(resolve => signal.addEventListener('abort', resolve, { once: true })); return { status: 'cancelled', draining: true }; }, { resources: { model: 1 } }),
    task('waiting', async () => { waitingBegan = true; return { status: 'completed' }; }, { resources: { model: 1 } }),
    task('dependent', async () => { throw new Error('must not run'); }, { deps: ['cancel'] }),
  ], { pool }).start();
  await until(() => began); assert.equal(c.cancel('cancel'), true);
  await until(() => c.snapshot().draining.includes('cancel'));
  assert.doesNotThrow(() => process.kill(foreign.pid, 0));
  assert.equal(waitingBegan, false); assert.equal(pool.inspect().resources.model, 1);
  assert.equal(c.confirmDrained('cancel', 'foreign-token'), false);
  // Wait until the aborted callback itself has settled before confirming remote idle.
  await until(() => c.confirmDrained('cancel', c.drainToken('cancel')));
  const result = await c.done; assert.equal(waitingBegan, true);
  assert.deepEqual(result.tasks.map(x => x.state), ['cancelled', 'succeeded', 'blocked']);
  assert.doesNotThrow(() => process.kill(foreign.pid, 0)); assert.equal(pool.inspect().active, 0);
  assert.throws(() => new Coordinator([task('pid', async () => {}, { pid: foreign.pid })]), e => e.code === 'invalid_shape');
});

test('timeout cannot release an unsettled callback; cancellation before dispatch runs no callback', async () => {
  let resolveWork, invoked = false;
  const pool = new ResourcePool({ cpu: 1 });
  const run = new Coordinator([task('slow', () => new Promise(resolve => { resolveWork = resolve; }), { timeoutMs: 20, resources: { cpu: 1 } })], { pool }).start();
  await until(() => run.snapshot().draining.includes('slow'));
  assert.equal(run.confirmDrained('slow', run.drainToken('slow')), false); assert.equal(pool.inspect().active, 1);
  resolveWork({ status: 'cancelled', draining: true });
  await until(() => run.confirmDrained('slow', run.drainToken('slow'))); assert.equal((await run.done).tasks[0].state, 'failed');
  const immediate = new Coordinator([task('before', async () => { invoked = true; return { status: 'completed' }; })]).start();
  immediate.cancel('before'); await immediate.done; assert.equal(invoked, false);
});

test('new native sources and tests are explicitly selected by existing release source trees', () => {
  const files = selected();
  for (const file of ['scripts/native/contracts.mjs', 'scripts/native/executors.mjs', 'scripts/native/coordinator.mjs', 'scripts/native/bridges.mjs',
    'tests/native-executors.test.mjs', 'tests/native-coordinator.test.mjs', 'tests/native-bridges.test.mjs', 'docs/NATIVE-BOUNDARY.md']) assert.ok(files.includes(file), file);
});
