import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { ExecutorRegistry } from '../scripts/native/executors.mjs';
import { hash, admitEngine } from '../scripts/native/contracts.mjs';
import { EXTERNAL_LEAD_MODEL } from '../plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs';

const input = { messages: [{ role: 'user', content: 'synthetic private input' }] };
const limits = { requests: 10, maxOutputTokens: 32, totalOutputTokens: 320, maxInputBytes: 4096, maxResponseBytes: 8192, timeoutMs: 1000 };
const model = 'fixture-exact-model';
const response = (kind, text = 'fixture output') => kind === 'openai-responses'
  ? { model, status: 'completed', output: [{ type: 'message', role: 'assistant', content: [{ type: 'output_text', text }] }], usage: { input_tokens: 3, output_tokens: 2 } }
  : kind === 'anthropic-messages' ? { model, stop_reason: 'end_turn', content: [{ type: 'text', text }], usage: { input_tokens: 3, output_tokens: 2 } }
    : { model, choices: [{ finish_reason: 'stop', message: { content: text } }], usage: { prompt_tokens: 3, completion_tokens: 2 } };

async function fixture(t) {
  const received = []; let handler;
  const server = http.createServer(async (req, res) => {
    let body = ''; for await (const chunk of req) body += chunk;
    received.push({ url: req.url, headers: req.headers, body: JSON.parse(body) });
    handler(req, res);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => { server.closeAllConnections(); return new Promise(resolve => server.close(resolve)); });
  const set = (body, status = 200) => { handler = (_, res) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); }; };
  return { baseUrl: `http://127.0.0.1:${server.address().port}/v1`, received, set, custom: fn => { handler = fn; } };
}
const route = (baseUrl, kind = 'openai-responses', extra = {}) => ({ id: 'route', kind, model, baseUrl, credentialEnv: 'FIXTURE_ROUTE_KEY',
  ...(kind === 'anthropic-messages' ? { apiVersion: '2026-10-21' } : {}), limits: { ...limits }, ...extra });
const registry = config => new ExecutorRegistry([config], { env: { FIXTURE_ROUTE_KEY: 'fixture-isolated-credential', UNRELATED_KEY: 'never-forward-this' } });

test('real HTTP transport uses each official protocol, exact model, isolated auth and redacted evidence', async t => {
  const f = await fixture(t);
  for (const kind of ['openai-responses', 'anthropic-messages', 'qwen-chat']) {
    f.set(response(kind));
    const result = await registry(route(f.baseUrl, kind)).execute('route', input);
    assert.equal(result.status, 'completed'); assert.equal(result.text, 'fixture output'); assert.equal(result.draining, false);
    assert.deepEqual(result.evidence.usage, { inputTokens: 3, outputTokens: 2 });
    assert.equal(result.evidence.inputHash, hash(input)); assert.equal(result.evidence.requestedModel, model); assert.equal(result.evidence.observedModel, model);
    const request = f.received.at(-1);
    assert.equal(request.url, `/v1/${kind === 'openai-responses' ? 'responses' : kind === 'anthropic-messages' ? 'messages' : 'chat/completions'}`);
    assert.equal(request.body.model, model); assert.equal(request.body.stream, false);
    assert.equal(request.headers[kind === 'anthropic-messages' ? 'x-api-key' : 'authorization'], kind === 'anthropic-messages' ? 'fixture-isolated-credential' : 'Bearer fixture-isolated-credential');
    assert.ok(!JSON.stringify(request).includes('never-forward-this'));
    const evidence = JSON.stringify(result.evidence);
    for (const privateValue of ['fixture-isolated-credential', 'synthetic private input', 'fixture output', f.baseUrl]) assert.ok(!evidence.includes(privateValue));
  }
});

test('Responses structured output is locally validated; refusals/incomplete/tool output never become success', async t => {
  const f = await fixture(t), r = registry(route(f.baseUrl));
  const schema = { type: 'object', properties: { answer: { type: 'integer' } }, required: ['answer'], additionalProperties: false };
  f.set(response('openai-responses', '{"answer":42}'));
  const ok = await r.execute('route', { ...input, outputSchema: schema });
  assert.deepEqual(ok.value, { answer: 42 }); assert.equal(f.received.at(-1).body.text.format.strict, true);
  for (const text of ['{"answer":"wrong"}', '{"answer":42,"extra":true}', 'not json']) {
    f.set(response('openai-responses', text)); assert.equal((await r.execute('route', { ...input, outputSchema: schema })).status, 'invalid_structured_output');
  }
  f.set({ model, status: 'completed', output: [{ type: 'message', role: 'assistant', content: [{ type: 'refusal', refusal: 'do not log this body' }] }] });
  const refusal = await r.execute('route', input); assert.equal(refusal.status, 'refused'); assert.equal(refusal.text, null); assert.ok(!JSON.stringify(refusal).includes('do not log'));
  f.set({ ...response('openai-responses'), status: 'incomplete' }); assert.equal((await r.execute('route', input)).status, 'incomplete');
  f.set({ ...response('openai-responses'), status: 'in_progress' }); const progress = await r.execute('route', input); assert.equal(progress.draining, true);
  f.set({ ...response('openai-responses'), output: [{ type: 'function_call', name: 'shell', arguments: '{}' }] });
  assert.equal((await r.execute('route', input)).status, 'unsupported_output');
});

test('contradictory nested status and malformed Responses messages cannot release text or structured values', async t => {
  const f = await fixture(t), r = registry(route(f.baseUrl));
  const schema = { type: 'object', properties: { answer: { type: 'integer' } }, required: ['answer'], additionalProperties: false };
  const good = { type: 'message', role: 'assistant', content: [{ type: 'output_text', text: '{"answer":42}' }] };
  const messages = [
    { ...good, status: 'incomplete' }, { ...good, status: 'in_progress' }, { ...good, status: 'unknown' },
    { ...good, role: 'user' }, { type: 'message', content: good.content },
    { ...good, content: null }, { ...good, content: [null] }, { ...good, content: [{ text: 'malformed' }] }, null,
  ];
  for (const message of messages) {
    f.set({ ...response('openai-responses'), output: [message] });
    const result = await r.execute('route', { ...input, outputSchema: schema });
    assert.equal(result.status, 'invalid_response'); assert.equal(result.text, null); assert.ok(!('value' in result));
    assert.equal(result.evidence.outputHash, null);
  }
});

test('Anthropic and Qwen refusal/length/tool cases and exact-model mismatch fail closed', async t => {
  const f = await fixture(t);
  for (const kind of ['anthropic-messages', 'qwen-chat']) {
    const r = registry(route(f.baseUrl, kind));
    const a = response(kind);
    if (kind === 'anthropic-messages') a.stop_reason = 'refusal'; else a.choices[0].message.refusal = 'refused';
    f.set(a); assert.equal((await r.execute('route', input)).status, 'refused');
    const b = response(kind); if (kind === 'anthropic-messages') b.stop_reason = 'max_tokens'; else b.choices[0].finish_reason = 'length';
    f.set(b); assert.equal((await r.execute('route', input)).status, 'incomplete');
    const c = response(kind); if (kind === 'anthropic-messages') { c.stop_reason = 'tool_use'; c.content = [{ type: 'tool_use' }]; }
    else c.choices[0].message.tool_calls = [];
    f.set(c); assert.equal((await r.execute('route', input)).status, 'unsupported_output');
    f.set({ ...response(kind), model: 'unexpected-other-model' }); const mismatch = await r.execute('route', input);
    assert.equal(mismatch.status, 'model_mismatch'); assert.equal(mismatch.text, null); assert.equal(mismatch.evidence.observedModel, null);
  }
});

test('auth/API errors, malformed/oversize replies and redirects do not leak server text or retry', async t => {
  const f = await fixture(t), r = registry(route(f.baseUrl));
  for (const status of [401, 403, 429, 500]) {
    f.set({ error: 'fixture-isolated-credential synthetic private input' }, status);
    const result = await r.execute('route', input);
    assert.equal(result.status, [401, 403].includes(status) ? 'auth_error' : 'http_error'); assert.ok(!JSON.stringify(result).includes('fixture-isolated-credential'));
  }
  const before = f.received.length;
  f.custom((_, res) => { res.writeHead(302, { location: '/stolen' }); res.end(); });
  assert.equal((await r.execute('route', input)).status, 'transport_or_parse_error'); assert.equal(f.received.length, before + 1);
  f.custom((_, res) => res.end('not JSON')); assert.equal((await r.execute('route', input)).status, 'transport_or_parse_error');
  f.set(response('openai-responses', 'x'.repeat(9000))); assert.equal((await r.execute('route', input)).status, 'response_budget');
});

test('request/input/output budgets reserve atomically, including unknown usage', async t => {
  const f = await fixture(t);
  const r = registry(route(f.baseUrl, 'openai-responses', { limits: { ...limits, requests: 1 } }));
  f.set(response('openai-responses'));
  const first = r.execute('route', input); await assert.rejects(r.execute('route', input), e => e.code === 'route_budget');
  await first; assert.equal(f.received.length, 1);
  const unknown = registry(route(f.baseUrl, 'openai-responses', { limits: { ...limits, totalOutputTokens: 32 } }));
  const body = response('openai-responses'); delete body.usage; f.set(body);
  const noUsage = await unknown.execute('route', input); assert.equal(noUsage.evidence.usage, null); assert.equal(noUsage.evidence.budget.outputReserved, 32);
  await assert.rejects(unknown.execute('route', input), e => e.code === 'route_budget');
  const fresh = registry(route(f.baseUrl));
  await assert.rejects(fresh.execute('route', { messages: [{ role: 'user', content: 'x'.repeat(5000) }] }), e => e.code === 'input_budget');
  f.set({ ...response('openai-responses'), usage: { input_tokens: 1, output_tokens: 33 } });
  assert.equal((await fresh.execute('route', input)).status, 'response_budget');
});

test('timeouts and cancellation abort HTTP locally and report unknown remote settlement', async t => {
  const f = await fixture(t);
  f.custom(() => {});
  const r = registry(route(f.baseUrl, 'openai-responses', { limits: { ...limits, timeoutMs: 30 } }));
  const timeout = await r.execute('route', input); assert.equal(timeout.status, 'timeout'); assert.equal(timeout.draining, true);
  const cancel = new AbortController(); const pending = registry(route(f.baseUrl)).execute('route', input, { signal: cancel.signal });
  cancel.abort(); const cancelled = await pending; assert.equal(cancelled.status, 'cancelled'); assert.equal(cancelled.evidence.remoteSettlement, 'unknown');
  const pre = new AbortController(); pre.abort(); await assert.rejects(r.execute('route', input, { signal: pre.signal }), e => e.code === 'cancelled_before_dispatch');
});

test('typed configuration rejects ambiguous routes/credentials/authority and never reads fallback env', async t => {
  const f = await fixture(t), config = route(f.baseUrl);
  assert.throws(() => new ExecutorRegistry([{ ...config, model: undefined }]), e => e.code === 'invalid_route');
  assert.throws(() => new ExecutorRegistry([{ ...config, shell: 'ignored?' }]), e => e.code === 'invalid_shape');
  assert.throws(() => new ExecutorRegistry([{ ...config, baseUrl: 'http://example.invalid/v1' }]), e => e.code === 'invalid_endpoint');
  assert.throws(() => new ExecutorRegistry([{ ...config, baseUrl: 'https://user:password@example.invalid/v1' }]), e => e.code === 'invalid_endpoint');
  assert.throws(() => new ExecutorRegistry([config, { ...config, id: 'second' }]), e => e.code === 'shared_credential_reference');
  const unavailable = new ExecutorRegistry([config], { env: { OPENAI_API_KEY: 'must-not-be-used' } });
  assert.equal(unavailable.doctor('route').available, false);
  await assert.rejects(unavailable.execute('route', input), e => e.code === 'credential_unavailable'); assert.equal(f.received.length, 0);
  const local = new ExecutorRegistry([route(f.baseUrl, 'qwen-chat', { credentialEnv: null })], { env: {} });
  f.set(response('qwen-chat')); assert.equal((await local.execute('route', input)).status, 'completed'); assert.equal(f.received.at(-1).headers.authorization, undefined);
  await assert.rejects(local.execute('route', { ...input, outputSchema: { type: 'string' } }), e => e.code === 'unsupported_capability');
  assert.equal(admitEngine().engineId, 'addax-composite-20260916');
  assert.throws(() => admitEngine({ root: '/nonexistent-addax-engine' }), e => e.code === 'engine_provenance_unbound');
});

test('explicit host bridges preserve native/subscription boundary and strict Claude model', async () => {
  const config = { id: 'host', kind: 'native-host', model, limits };
  const missing = new ExecutorRegistry([config]); await assert.rejects(missing.execute('host', input), e => e.code === 'bridge_unavailable');
  let seen;
  const r = new ExecutorRegistry([config], { bridges: { host: async request => {
    seen = request; return { status: 'completed', model, text: 'host callback output', usage: { inputTokens: 1, outputTokens: 1 } };
  } } });
  assert.equal((await r.execute('host', input)).status, 'completed'); assert.equal(seen.inputHash, hash(input)); assert.ok(Object.isFrozen(seen.input)); assert.ok(!('env' in seen));
  assert.throws(() => new ExecutorRegistry([{ ...config, kind: 'claude-subscription', model: 'other-claude' }]), e => e.code === 'unsupported_subscription_model');
  const subscription = new ExecutorRegistry([{ ...config, kind: 'claude-subscription', model: EXTERNAL_LEAD_MODEL }], { bridges: { host: async () => ({ status: 'completed', model: EXTERNAL_LEAD_MODEL, text: 'fixture subscription callback' }) } });
  assert.equal((await subscription.execute('host', input)).evidence.kind, 'claude-subscription');
  const hanging = new ExecutorRegistry([{ ...config, limits: { ...limits, timeoutMs: 20 } }], { bridges: { host: () => new Promise(() => {}) } });
  const timeout = await hanging.execute('host', input); assert.equal(timeout.status, 'timeout'); assert.equal(timeout.draining, true);
});
