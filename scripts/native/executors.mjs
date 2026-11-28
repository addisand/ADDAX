import { EXTERNAL_LEAD_MODEL } from '../../plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs';
import { BoundaryError, fail, keys, integer, identifier, canonical, hash, snapshot } from './contracts.mjs';

const HTTP_KINDS = ['openai-responses', 'anthropic-messages', 'qwen-chat'];
const HOST_KINDS = ['native-host', 'claude-subscription'];
const MODEL = /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$/;
const ENV = /^[A-Z][A-Z0-9_]{0,127}$/;
const LIMIT_KEYS = ['requests', 'maxOutputTokens', 'totalOutputTokens', 'maxInputBytes', 'maxResponseBytes', 'timeoutMs'];

function routeConfig(route) {
  keys(route, ['id', 'kind', 'model', 'baseUrl', 'credentialEnv', 'apiVersion', 'effort', 'limits']);
  identifier(route.id);
  if (![...HTTP_KINDS, ...HOST_KINDS].includes(route.kind) || typeof route.model !== 'string' || !MODEL.test(route.model)) fail('invalid_route');
  keys(route.limits, LIMIT_KEYS);
  for (const name of LIMIT_KEYS) integer(route.limits[name], 1, name === 'timeoutMs' ? 300_000 : 100_000_000);
  if (route.limits.maxOutputTokens > route.limits.totalOutputTokens) fail('invalid_budget');
  if (route.kind === 'claude-subscription' && route.model !== EXTERNAL_LEAD_MODEL) fail('unsupported_subscription_model');
  if (HOST_KINDS.includes(route.kind)) {
    if (route.baseUrl !== undefined || route.credentialEnv !== undefined || route.apiVersion !== undefined || route.effort !== undefined) fail('host_route_has_transport');
  } else {
    let url;
    try { url = new URL(route.baseUrl); } catch { fail('invalid_endpoint'); }
    const local = ['127.0.0.1', '[::1]', 'localhost'].includes(url.hostname);
    if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) || url.username || url.password || url.search || url.hash) fail('invalid_endpoint');
    if (route.credentialEnv !== null && (typeof route.credentialEnv !== 'string' || !ENV.test(route.credentialEnv))) fail('invalid_credential_reference');
    if (route.credentialEnv === null && !(route.kind === 'qwen-chat' && local)) fail('credential_required');
    if (route.kind === 'anthropic-messages') {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(route.apiVersion ?? '')) fail('api_version_required');
    } else if (route.apiVersion !== undefined) fail('unsupported_api_version');
    if (route.effort !== undefined && !(route.kind === 'openai-responses' ? ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max']
      : route.kind === 'anthropic-messages' ? ['low', 'medium', 'high', 'xhigh', 'max'] : []).includes(route.effort)) fail('unsupported_effort');
  }
  return snapshot(route);
}

function requestInput(input, limit) {
  keys(input, ['messages', 'outputSchema']);
  if (!Array.isArray(input.messages) || !input.messages.length || input.messages.length > 1000) fail('invalid_messages');
  for (const message of input.messages) {
    keys(message, ['role', 'content']);
    if (!['system', 'user', 'assistant'].includes(message.role) || typeof message.content !== 'string') fail('invalid_messages');
  }
  if (Buffer.byteLength(canonical(input)) > limit) fail('input_budget');
  if (input.outputSchema !== undefined) validateSchema(input.outputSchema);
  return snapshot(input);
}

function validateSchema(schema, depth = 0) {
  if (depth > 16) fail('unsupported_schema');
  keys(schema, ['type', 'properties', 'required', 'additionalProperties', 'items', 'enum']);
  if (!['object', 'array', 'string', 'number', 'integer', 'boolean', 'null'].includes(schema.type)) fail('unsupported_schema');
  if (schema.enum !== undefined && (!Array.isArray(schema.enum) || !schema.enum.length || schema.enum.length > 100)) fail('unsupported_schema');
  if (schema.type === 'object') {
    if (!schema.properties || Object.getPrototypeOf(schema.properties) !== Object.prototype || schema.additionalProperties !== false
        || !Array.isArray(schema.required) || Object.keys(schema.properties).length > 100
        || new Set(schema.required).size !== schema.required.length || schema.required.length !== Object.keys(schema.properties).length
        || schema.required.some(k => !Object.hasOwn(schema.properties, k))) fail('unsupported_schema');
    Object.values(schema.properties).forEach(s => validateSchema(s, depth + 1));
  } else if (schema.type === 'array') validateSchema(schema.items, depth + 1);
  else if (['properties', 'required', 'additionalProperties', 'items'].some(k => schema[k] !== undefined)) fail('unsupported_schema');
}

function conforms(value, schema) {
  if (schema.enum && !schema.enum.some(v => canonical(v) === canonical(value))) return false;
  switch (schema.type) {
    case 'object': return value !== null && typeof value === 'object' && !Array.isArray(value)
      && schema.required.every(k => Object.hasOwn(value, k)) && Object.keys(value).every(k => Object.hasOwn(schema.properties, k) && conforms(value[k], schema.properties[k]));
    case 'array': return Array.isArray(value) && value.every(v => conforms(v, schema.items));
    case 'integer': return Number.isSafeInteger(value);
    case 'number': return typeof value === 'number' && Number.isFinite(value);
    case 'null': return value === null;
    default: return typeof value === schema.type;
  }
}

function wire(route, input) {
  const max = route.limits.maxOutputTokens;
  if (route.kind === 'openai-responses') {
    return { suffix: 'responses', body: { model: route.model, input: input.messages, max_output_tokens: max, store: false, stream: false,
      ...(route.effort ? { reasoning: { effort: route.effort } } : {}),
      ...(input.outputSchema ? { text: { format: { type: 'json_schema', name: 'addax_result', strict: true, schema: input.outputSchema } } } : {}) } };
  }
  if (route.kind === 'anthropic-messages') {
    const system = input.messages.filter(m => m.role === 'system');
    // Avoid silently moving an interleaved system instruction in this text-only boundary.
    if (system.length > 1 || (system.length && input.messages[0].role !== 'system')) fail('invalid_messages');
    const messages = input.messages.filter(m => m.role !== 'system');
    if (!messages.length) fail('invalid_messages');
    return { suffix: 'messages', body: { model: route.model, messages, max_tokens: max, stream: false,
      ...(system.length ? { system: system[0].content } : {}),
      ...((route.effort || input.outputSchema) ? { output_config: { ...(route.effort ? { effort: route.effort } : {}),
        ...(input.outputSchema ? { format: { type: 'json_schema', schema: input.outputSchema } } : {}) } } : {}) } };
  }
  if (input.outputSchema) fail('unsupported_capability');
  return { suffix: 'chat/completions', body: { model: route.model, messages: input.messages, max_tokens: max, stream: false } };
}

function usage(raw, kind) {
  if (!raw || typeof raw !== 'object') return null;
  const a = kind === 'qwen-chat' ? raw.prompt_tokens : raw.input_tokens;
  const b = kind === 'qwen-chat' ? raw.completion_tokens : raw.output_tokens;
  return [a, b].every(v => Number.isSafeInteger(v) && v >= 0) ? { inputTokens: a, outputTokens: b } : null;
}

function parse(raw, kind) {
  if (!raw || typeof raw !== 'object' || typeof raw.model !== 'string') fail('invalid_response');
  let text = '', status;
  if (kind === 'openai-responses') {
    if (!Array.isArray(raw.output)) fail('invalid_response');
    // Never promote text from a contradictory or malformed message envelope,
    // even if the provider's outer status claims completion.
    for (const item of raw.output) {
      if (!item || typeof item !== 'object' || typeof item.type !== 'string') fail('invalid_response');
      if (item.type === 'message' && (item.role !== 'assistant' || !Array.isArray(item.content)
          || (item.status !== undefined && item.status !== 'completed')
          || item.content.some(block => !block || typeof block !== 'object' || typeof block.type !== 'string'))) fail('invalid_response');
    }
    const blocks = raw.output.flatMap(item => item.type === 'message' && Array.isArray(item.content) ? item.content : []);
    status = blocks.some(b => b.type === 'refusal') ? 'refused' : raw.status === 'completed' ? 'completed'
      : ['incomplete', 'in_progress', 'queued', 'cancelled'].includes(raw.status) ? 'incomplete' : 'invalid_response';
    if (raw.output.some(item => !['message', 'reasoning'].includes(item.type))) status = 'unsupported_output';
    if (blocks.some(b => !['output_text', 'refusal'].includes(b.type))) status = 'unsupported_output';
    if (blocks.some(b => b.type === 'output_text' && typeof b.text !== 'string')) fail('invalid_response');
    text = blocks.filter(b => b.type === 'output_text').map(b => b.text).join('');
  } else if (kind === 'anthropic-messages') {
    if (!Array.isArray(raw.content)) fail('invalid_response');
    status = raw.stop_reason === 'refusal' ? 'refused' : raw.stop_reason === 'end_turn' ? 'completed'
      : ['max_tokens', 'pause_turn'].includes(raw.stop_reason) ? 'incomplete' : 'unsupported_output';
    if (raw.content.some(b => b.type !== 'text')) status = 'unsupported_output';
    if (raw.content.some(b => b.type === 'text' && typeof b.text !== 'string')) fail('invalid_response');
    text = raw.content.filter(b => b.type === 'text').map(b => b.text).join('');
  } else {
    if (!Array.isArray(raw.choices) || raw.choices.length !== 1 || !raw.choices[0].message) fail('invalid_response');
    const choice = raw.choices[0];
    status = choice.message.refusal || choice.finish_reason === 'content_filter' ? 'refused' : choice.finish_reason === 'stop' ? 'completed'
      : choice.finish_reason === 'length' ? 'incomplete' : 'unsupported_output';
    if (choice.message.tool_calls) status = 'unsupported_output';
    text = choice.message.content;
    if (status === 'completed' && typeof text !== 'string') fail('invalid_response');
  }
  return { status, model: raw.model, text: typeof text === 'string' ? text : '', usage: usage(raw.usage, kind),
    draining: kind === 'openai-responses' && !['completed', 'incomplete', 'cancelled', 'failed'].includes(raw.status) };
}

async function boundedJson(response, limit) {
  const reader = response.body?.getReader();
  if (!reader) fail('invalid_response');
  let bytes = 0; const chunks = [];
  try {
    for (;;) {
      const { done, value } = await reader.read(); if (done) break;
      bytes += value.byteLength; if (bytes > limit) fail('response_budget'); chunks.push(value);
    }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } finally { await reader.cancel().catch(() => {}); }
}

export class ExecutorRegistry {
  #routes = new Map(); #budget = new Map(); #env; #bridges;
  constructor(routes, { env = process.env, bridges = {} } = {}) {
    if (!Array.isArray(routes) || !routes.length || routes.length > 128) fail('invalid_routes');
    this.#env = new Map(); this.#bridges = new Map(Object.entries(bridges));
    const credentials = new Set();
    for (const raw of routes) {
      const route = routeConfig(raw);
      if (this.#routes.has(route.id)) fail('duplicate_route');
      if (route.credentialEnv) {
        if (credentials.has(route.credentialEnv)) fail('shared_credential_reference'); credentials.add(route.credentialEnv);
        this.#env.set(route.credentialEnv, Object.hasOwn(env, route.credentialEnv) ? env[route.credentialEnv] : undefined);
      }
      this.#routes.set(route.id, route); this.#budget.set(route.id, { requests: 0, outputReserved: 0 });
    }
  }
  doctor(id) {
    const route = this.#routes.get(id); if (!route) fail('unknown_route');
    return snapshot({ id, kind: route.kind, model: route.model, available: HOST_KINDS.includes(route.kind)
      ? typeof this.#bridges.get(id) === 'function' : route.credentialEnv === null || Boolean(this.#env.get(route.credentialEnv)),
    readiness: 'configuration-only', budget: this.#budget.get(id) });
  }
  async execute(id, rawInput, { signal } = {}) {
    const route = this.#routes.get(id); if (!route) fail('unknown_route');
    const input = requestInput(rawInput, route.limits.maxInputBytes);
    const isHost = HOST_KINDS.includes(route.kind);
    const request = isHost ? null : wire(route, input);
    const credential = isHost || route.credentialEnv === null ? null : this.#env.get(route.credentialEnv);
    if (!isHost && route.credentialEnv && (typeof credential !== 'string' || !credential || /[\r\n]/.test(credential))) fail('credential_unavailable');
    if (isHost && typeof this.#bridges.get(id) !== 'function') fail('bridge_unavailable');
    const budget = this.#budget.get(id), max = route.limits.maxOutputTokens;
    if (budget.requests >= route.limits.requests || budget.outputReserved + max > route.limits.totalOutputTokens) fail('route_budget');
    if (signal?.aborted) fail('cancelled_before_dispatch');
    budget.requests++; budget.outputReserved += max; // Reserve synchronously before transport; failures do not refund unknown remote work.
    const controller = new AbortController(); let timedOut = false, dispatched = false;
    const cancel = () => controller.abort(); signal?.addEventListener('abort', cancel, { once: true });
    const timer = setTimeout(() => { timedOut = true; controller.abort(); }, route.limits.timeoutMs);
    const start = performance.now(); let parsed, observed = null, transportSettled = false;
    try {
      dispatched = true;
      if (isHost) {
        // Trusted callback must settle only when its owned work is quiescent, or
        // explicitly report draining. No PID/command/env is accepted here.
        const abort = new Promise((_, reject) => controller.signal.addEventListener('abort', () => reject(new BoundaryError('aborted')), { once: true }));
        const result = await Promise.race([this.#bridges.get(id)(Object.freeze({ route, input, inputHash: hash(input), signal: controller.signal })), abort]);
        keys(result, ['status', 'model', 'text', 'usage', 'draining']);
        if (!['completed', 'refused', 'incomplete', 'cancelled', 'failed'].includes(result.status)
            || typeof result.model !== 'string' || (result.status === 'completed' && typeof result.text !== 'string')
            || (result.draining !== undefined && typeof result.draining !== 'boolean')) fail('invalid_response');
        if (Buffer.byteLength(canonical(result)) > route.limits.maxResponseBytes) fail('response_budget');
        transportSettled = !result.draining;
        parsed = { ...result, text: result.text ?? '', usage: result.usage ? usage({ input_tokens: result.usage.inputTokens, output_tokens: result.usage.outputTokens }, 'host') : null };
      } else {
        const headers = { 'content-type': 'application/json', ...(credential ? route.kind === 'anthropic-messages' ? { 'x-api-key': credential } : { authorization: `Bearer ${credential}` } : {}),
          ...(route.kind === 'anthropic-messages' ? { 'anthropic-version': route.apiVersion } : {}) };
        const endpoint = `${route.baseUrl.replace(/\/+$/, '')}/${request.suffix}`;
        const response = await fetch(endpoint, { method: 'POST', headers, body: JSON.stringify(request.body), redirect: 'error', signal: controller.signal });
        if (!response.ok) {
          await response.body?.cancel(); transportSettled = true;
          parsed = { status: [401, 403].includes(response.status) ? 'auth_error' : 'http_error', text: '', usage: null };
        } else {
          const raw = await boundedJson(response, route.limits.maxResponseBytes); transportSettled = true;
          parsed = parse(raw, route.kind);
        }
      }
      if (controller.signal.aborted) parsed = { status: timedOut ? 'timeout' : 'cancelled', text: '', usage: parsed.usage, draining: parsed.draining ?? !isHost };
      if (parsed.model !== undefined) {
        if (parsed.model !== route.model) parsed = { status: 'model_mismatch', text: '', usage: parsed.usage, draining: parsed.draining };
        else observed = route.model;
      }
      if (parsed.usage?.outputTokens > max) parsed = { status: 'response_budget', text: '', usage: parsed.usage, draining: parsed.draining };
      if (parsed.status === 'completed' && input.outputSchema) {
        let value;
        try { value = JSON.parse(parsed.text); } catch { fail('invalid_structured_output'); }
        if (!conforms(value, input.outputSchema)) fail('invalid_structured_output');
        parsed.value = value;
      }
    } catch (error) {
      parsed = { status: controller.signal.aborted ? timedOut ? 'timeout' : 'cancelled'
        : error instanceof BoundaryError ? error.code : 'transport_or_parse_error', text: '', usage: null, draining: dispatched && !transportSettled };
    } finally { clearTimeout(timer); signal?.removeEventListener('abort', cancel); }
    if (parsed.usage) budget.outputReserved = Math.max(0, budget.outputReserved - max + parsed.usage.outputTokens);
    const result = { status: parsed.status, draining: Boolean(parsed.draining), text: parsed.status === 'completed' ? parsed.text : null,
      ...(parsed.value !== undefined ? { value: parsed.value } : {}),
      evidence: { schema_version: 1, routeId: id, kind: route.kind, requestedModel: route.model, observedModel: observed,
        inputHash: hash(input), outputHash: parsed.status === 'completed' ? hash(parsed.text) : null,
        elapsedMs: Math.round(performance.now() - start), usage: parsed.usage, endpointHash: isHost ? null : hash(route.baseUrl),
        status: parsed.status, observationSource: isHost ? 'host-reported' : 'provider-response',
        remoteSettlement: parsed.draining ? 'unknown' : 'settled', budget: { ...budget } } };
    return snapshot(result);
  }
}
