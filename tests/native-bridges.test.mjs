import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createNativeHostBridge, createSubscriptionBridge } from '../scripts/native/bridges.mjs';
import { ExecutorRegistry } from '../scripts/native/executors.mjs';
import { hash } from '../scripts/native/contracts.mjs';
import { EXTERNAL_LEAD_MODEL } from '../plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs';

const input = { messages: [{ role: 'user', content: 'bounded synthetic assignment' }] };
const limits = { requests: 2, maxOutputTokens: 32, totalOutputTokens: 64, maxInputBytes: 2048, maxResponseBytes: 4096, timeoutMs: 1000 };
function request(workspace) {
  return { schemaVersion: 1, requestId: 'req-1', runId: 'run-1', phase: 'phase-1', kind: 'worker_assignment', agentId: 'worker-1', parentAgentId: 'host-1',
    objective: 'Synthetic fixture only', workspace, paths: [workspace], acceptanceChecks: ['synthetic fixture check'], role: 'builder',
    budget: { authorized: true, usd: 0 }, lead: { id: 'lead-1', model: EXTERNAL_LEAD_MODEL, route: 'subscription' },
    assignment: { role: 'builder', brief: 'Synthetic bounded assignment' } };
}

test('native bridge uses existing scoped request/envelope/result validation and binds exact input', async t => {
  const workspace = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'addax-host-')));
  t.after(() => fs.rmSync(workspace, { recursive: true, force: true }));
  const req = request(workspace); let seen;
  const bridge = createNativeHostBridge({ request: req, workspace, expectedInputHash: hash(input), dispatch: async context => {
    seen = context;
    return { schemaVersion: 1, requestId: req.requestId, runId: req.runId, agentId: req.agentId, status: 'completed', outcome: 'synthetic host outcome',
      executor: 'codex-host', executorRoute: 'host', observedModel: 'fixture-native-model', usage: { inputTokens: 1, outputTokens: 2 },
      evidence: ['synthetic fixture only'], at: '2026-11-28T00:00:00Z' };
  } });
  const registry = new ExecutorRegistry([{ id: 'native', kind: 'native-host', model: 'fixture-native-model', limits }], { bridges: { native: bridge } });
  const result = await registry.execute('native', input);
  assert.equal(result.status, 'completed'); assert.equal(result.evidence.observationSource, 'host-reported');
  assert.equal(seen.envelope.action, 'native_worker_dispatch'); assert.equal(seen.envelope.executed, false);
  assert.equal(seen.envelope.automatic_execution, false); assert.equal(seen.request.budget.usd, 0);
  assert.equal(seen.envelope.workspace, workspace); assert.ok(Object.isFrozen(seen.request));
  const changed = await registry.execute('native', { messages: [{ role: 'user', content: 'different assignment' }] });
  assert.equal(changed.status, 'host_binding_mismatch');
  assert.throws(() => createNativeHostBridge({ request: { ...req, workspace: '/outside' }, workspace, expectedInputHash: hash(input), dispatch: async () => {} }), e => e.code === 'invalid_host_request');
  assert.throws(() => createNativeHostBridge({ request: { ...req, budget: { authorized: false, usd: 0 } }, workspace, expectedInputHash: hash(input), dispatch: async () => {} }), e => e.code === 'invalid_host_request');
});

test('subscription bridge reuses strict adapter profile validation and requires explicit host action', async () => {
  let calls = 0, seen;
  const bridge = createSubscriptionBridge({ expectedInputHash: hash(input), dispatch: async context => {
    calls++; seen = context; return { status: 'completed', model: EXTERNAL_LEAD_MODEL, text: 'synthetic subscription callback' };
  } });
  assert.equal(calls, 0);
  const registry = new ExecutorRegistry([{ id: 'subscription', kind: 'claude-subscription', model: EXTERNAL_LEAD_MODEL, limits }], { bridges: { subscription: bridge } });
  assert.equal((await registry.execute('subscription', input)).status, 'completed'); assert.equal(calls, 1);
  assert.equal(seen.envelope.adapter, 'claude-code-subscription'); assert.equal(seen.envelope.requires_host_action, true);
  assert.equal(seen.envelope.toolProfile, 'files'); assert.equal(seen.envelope.executed, false);
  assert.throws(() => createSubscriptionBridge({ expectedInputHash: hash(input), dispatch: async () => {}, toolProfile: 'unrestricted' }), /tool-profile/);
});

test('native results require exact request/run/agent identity; omitted and stale identifiers never succeed', async t => {
  const workspace = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'addax-host-identity-')));
  t.after(() => fs.rmSync(workspace, { recursive: true, force: true }));
  const req = request(workspace);
  for (const [field, value] of [['requestId', 'stale-request'], ['requestId', null], ['runId', 'stale-run'], ['runId', null], ['agentId', 'stale-agent']]) {
    const result = { schemaVersion: 1, requestId: req.requestId, runId: req.runId, agentId: req.agentId, status: 'completed', outcome: 'must not escape',
      executor: 'codex-host', executorRoute: 'host', observedModel: 'fixture-native-model', usage: {}, evidence: ['synthetic'], at: '2026-11-28T00:00:00Z' };
    if (value === null) delete result[field]; else result[field] = value;
    const bridge = createNativeHostBridge({ request: req, workspace, expectedInputHash: hash(input), dispatch: async () => result });
    const registry = new ExecutorRegistry([{ id: 'native', kind: 'native-host', model: 'fixture-native-model', limits }], { bridges: { native: bridge } });
    const actual = await registry.execute('native', input);
    assert.equal(actual.status, 'invalid_host_result', `${field}:${value}`); assert.equal(actual.text, null); assert.equal(actual.evidence.outputHash, null);
  }
});
