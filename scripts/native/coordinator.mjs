import fs from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { pathsOverlap } from '../../plugins/codex-on-crack/skills/crack/scripts/lib/plan.mjs';
import { fail, keys, integer, identifier, canonical, hash, snapshot } from './contracts.mjs';

// One controller process owns its participating jobs. Multiple coordinators in
// that process share a pool. These are not cross-process OS locks or a sandbox.
export class ResourcePool {
  #capacities; #leases = new Map(); #listeners = new Set();
  constructor(capacities = {}) {
    keys(capacities, Object.keys(capacities));
    for (const [name, count] of Object.entries(capacities)) { identifier(name); integer(count, 1, 128); }
    this.#capacities = snapshot(capacities);
  }
  validate(resources) {
    keys(resources, Object.keys(resources));
    for (const [name, count] of Object.entries(resources)) {
      if (!Object.hasOwn(this.#capacities, name)) fail('unknown_resource');
      integer(count, 1, this.#capacities[name]);
    }
  }
  acquire(owner, spec) {
    this.validate(spec.resources);
    for (const lease of this.#leases.values()) {
      if (spec.benchmark || lease.spec.benchmark) return null;
      if (spec.writer && lease.spec.writer && pathsOverlap(spec.writer, lease.spec.writer)) return null;
    }
    for (const [name, count] of Object.entries(spec.resources)) {
      const used = [...this.#leases.values()].reduce((sum, lease) => sum + (lease.spec.resources[name] ?? 0), 0);
      if (used + count > this.#capacities[name]) return null;
    }
    const token = randomUUID();
    this.#leases.set(token, { owner, spec: snapshot(spec) });
    return token;
  }
  release(owner, token) {
    const lease = this.#leases.get(token);
    if (!lease || lease.owner !== owner) return false;
    this.#leases.delete(token);
    for (const listener of this.#listeners) queueMicrotask(listener);
    return true;
  }
  subscribe(listener) { this.#listeners.add(listener); return () => this.#listeners.delete(listener); }
  inspect() {
    return snapshot({ active: this.#leases.size, benchmark: [...this.#leases.values()].some(l => l.spec.benchmark),
      resources: Object.fromEntries(Object.keys(this.#capacities).map(name => [name,
        [...this.#leases.values()].reduce((sum, l) => sum + (l.spec.resources[name] ?? 0), 0)])) });
  }
}

const sharedPool = new ResourcePool();
const TERMINAL = new Set(['succeeded', 'failed', 'blocked', 'cancelled']);

export class Coordinator {
  #pool; #max; #tasks = new Map(); #active = new Map(); #events = []; #owner = randomUUID();
  #started = false; #pumping = false; #resolve; #unsubscribe; #done;
  constructor(tasks, { pool = sharedPool, maxConcurrent = 4 } = {}) {
    integer(maxConcurrent, 1, 32);
    if (!(pool instanceof ResourcePool) || !Array.isArray(tasks) || !tasks.length || tasks.length > 1000) fail('invalid_plan');
    this.#pool = pool; this.#max = maxConcurrent;
    for (const raw of tasks) {
      keys(raw, ['id', 'deps', 'input', 'inputHash', 'writes', 'worktree', 'resources', 'benchmark', 'timeoutMs', 'run']);
      identifier(raw.id);
      if (this.#tasks.has(raw.id) || typeof raw.run !== 'function' || !Array.isArray(raw.deps)
          || new Set(raw.deps).size !== raw.deps.length || raw.deps.some(d => typeof d !== 'string')
          || typeof raw.writes !== 'boolean' || typeof raw.benchmark !== 'boolean') fail('invalid_task');
      const input = snapshot(raw.input);
      if (Buffer.byteLength(canonical(input)) > 1024 * 1024 || hash(input) !== raw.inputHash) fail('input_hash_mismatch');
      integer(raw.timeoutMs, 1, 300_000);
      let writer = null;
      let worktree = null;
      if (raw.worktree !== undefined) {
        if (typeof raw.worktree !== 'string' || !fs.statSync(raw.worktree).isDirectory()) fail('invalid_worktree');
        worktree = path.resolve(raw.worktree);
        if (raw.writes) {
          writer = fs.realpathSync(worktree);
          if (writer === path.parse(writer).root) fail('root_writer_scope');
        }
      } else if (raw.writes) fail('writer_requires_worktree');
      this.#pool.validate(raw.resources);
      const definition = snapshot({ id: raw.id, deps: raw.deps, inputHash: raw.inputHash, writes: raw.writes,
        writer, worktree, resources: raw.resources, benchmark: raw.benchmark, timeoutMs: raw.timeoutMs });
      this.#tasks.set(raw.id, { definition, definitionHash: hash(definition), input, run: raw.run, state: 'pending', value: null, valueHash: null });
    }
    const visiting = new Set(), visited = new Set();
    const visit = id => {
      if (visiting.has(id)) fail('dependency_cycle');
      if (visited.has(id)) return;
      const task = this.#tasks.get(id); if (!task) fail('missing_dependency');
      visiting.add(id); task.definition.deps.forEach(visit); visiting.delete(id); visited.add(id);
    };
    this.#tasks.forEach((_, id) => visit(id));
  }
  #event(id, state) {
    const task = this.#tasks.get(id); task.state = state;
    this.#events.push(snapshot({ index: this.#events.length, taskId: id, state,
      definitionHash: task.definitionHash, inputHash: task.definition.inputHash,
      valueHash: task.valueHash, monotonicMs: Math.round(performance.now()) }));
  }
  snapshot() {
    return snapshot({ tasks: [...this.#tasks].map(([id, task]) => ({ id, state: task.state,
      inputHash: task.definition.inputHash, definitionHash: task.definitionHash, valueHash: task.valueHash })),
    draining: [...this.#active].filter(([, work]) => work.task.state === 'draining').map(([id]) => id), events: this.#events });
  }
  start() {
    if (this.#started) fail('already_started'); this.#started = true;
    this.#done = new Promise(resolve => { this.#resolve = resolve; });
    this.#unsubscribe = this.#pool.subscribe(() => this.#pump());
    this.#pump();
    return Object.freeze({ done: this.#done, snapshot: () => this.snapshot(), cancel: id => this.cancel(id),
      drainToken: id => this.#active.get(id)?.drainToken ?? null,
      confirmDrained: (id, token) => this.confirmDrained(id, token) });
  }
  #writerCurrent(task) {
    if (!task.definition.writer) return true;
    try {
      const current = fs.realpathSync(task.definition.worktree);
      return current === task.definition.writer && fs.statSync(current).isDirectory();
    } catch { return false; }
  }
  #pump() {
    if (!this.#started || this.#pumping) return;
    this.#pumping = true;
    try {
      let changed;
      do {
        changed = false;
        for (const [id, task] of this.#tasks) {
          if (task.state !== 'pending') continue;
          const deps = task.definition.deps.map(d => this.#tasks.get(d));
          if (deps.some(d => TERMINAL.has(d.state) && d.state !== 'succeeded')) { this.#event(id, 'blocked'); changed = true; continue; }
          if (deps.some(d => d.state !== 'succeeded') || this.#active.size >= this.#max) continue;
          if (!this.#writerCurrent(task)) { this.#event(id, 'failed'); changed = true; continue; }
          const token = this.#pool.acquire(this.#owner, { writer: task.definition.writer,
            resources: task.definition.resources, benchmark: task.definition.benchmark });
          if (token === null) continue;
          const work = { task, token, controller: new AbortController(), drainToken: randomUUID(), settled: false, stop: null };
          this.#active.set(id, work); this.#event(id, 'running'); changed = true;
          work.timer = setTimeout(() => this.#stop(id, 'failed'), task.definition.timeoutMs);
          // Defer callback invocation, so synchronous exceptions take exactly the
          // same ownership/release path as rejected asynchronous work.
          Promise.resolve().then(() => {
            if (work.stop) return { status: 'cancelled' };
            if (!this.#writerCurrent(task)) return { status: 'failed' };
            return task.run(Object.freeze({ input: task.input,
              dependencies: snapshot(Object.fromEntries(task.definition.deps.map(d => [d, { value: this.#tasks.get(d).value,
                valueHash: this.#tasks.get(d).valueHash }]))), signal: work.controller.signal }));
          })
            .then(result => this.#settle(id, result), () => this.#settle(id, { status: 'failed' }));
        }
      } while (changed);
      if ([...this.#tasks.values()].every(t => TERMINAL.has(t.state))) {
        this.#unsubscribe?.(); this.#resolve?.(this.snapshot()); this.#resolve = null;
      }
    } finally { this.#pumping = false; }
  }
  #stop(id, outcome) {
    const work = this.#active.get(id);
    if (!work) return false;
    work.stop ??= outcome;
    this.#event(id, 'draining'); work.controller.abort();
    // Keep every lease until the trusted callback settles or an explicit
    // quiescence acknowledgment arrives. Never signal a supplied/foreign PID.
    return true;
  }
  cancel(id) {
    const task = this.#tasks.get(id); if (!task || !this.#started || TERMINAL.has(task.state)) return false;
    if (task.state === 'pending') { this.#event(id, 'cancelled'); this.#pump(); return true; }
    return this.#stop(id, 'cancelled');
  }
  #settle(id, raw) {
    const work = this.#active.get(id); if (!work) return;
    clearTimeout(work.timer); work.settled = true;
    let result;
    try {
      result = snapshot(raw);
      if (Buffer.byteLength(canonical(result)) > 1024 * 1024 || typeof result.status !== 'string'
          || (result.draining !== undefined && typeof result.draining !== 'boolean')) fail('invalid_callback_result');
    } catch { result = { status: 'failed' }; }
    if (result.draining) { work.stop ??= result.status === 'cancelled' ? 'cancelled' : 'failed'; this.#event(id, 'draining'); return; }
    if (!work.stop && result.status === 'completed') { work.task.value = result; work.task.valueHash = hash(result); }
    const state = work.stop ?? (result.status === 'completed' ? 'succeeded' : result.status === 'cancelled' ? 'cancelled' : 'failed');
    this.#release(id, state);
  }
  #release(id, state) {
    const work = this.#active.get(id); if (!work) return;
    clearTimeout(work.timer); this.#pool.release(this.#owner, work.token); this.#active.delete(id); this.#event(id, state); this.#pump();
  }
  confirmDrained(id, token) {
    const work = this.#active.get(id);
    // An acknowledgment cannot race an unsettled callback: it could still
    // mutate files after a replacement writer starts.
    if (!work || work.task.state !== 'draining' || !work.settled || token !== work.drainToken) return false;
    this.#release(id, work.stop ?? 'failed'); return true;
  }
}
