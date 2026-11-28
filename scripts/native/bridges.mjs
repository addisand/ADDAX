import { validateLeadRequest, validateWorkerResult, hostActionEnvelope, EXTERNAL_LEAD_MODEL } from '../../plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs';
import { buildLeadArgs, canonicalPathSync } from '../../plugins/codex-on-crack/skills/crack/scripts/lib/external-lead.mjs';
import { fail, hash, snapshot } from './contracts.mjs';

function binding(expectedInputHash, dispatch) {
  if (typeof expectedInputHash !== 'string' || !/^[a-f0-9]{64}$/.test(expectedInputHash) || typeof dispatch !== 'function') fail('invalid_host_binding');
}

// The host still owns dispatch, role resolution, permissions, route/auth
// preflight and actual client evidence. This wrapper never spawns a coding CLI.
export function createNativeHostBridge({ request, workspace, expectedInputHash, dispatch }) {
  binding(expectedInputHash, dispatch);
  const original = snapshot(request);
  const validate = () => {
    const checked = validateLeadRequest(original, { workspace, canonicalize: canonicalPathSync });
    if (!checked.ok || checked.request.kind !== 'worker_assignment') fail('invalid_host_request');
    return checked.request;
  };
  const admitted = validate(), requestHash = hash(admitted);
  return async ({ route, input, inputHash, signal }) => {
    if (route.kind !== 'native-host' || inputHash !== expectedInputHash || hash(input) !== expectedInputHash) fail('host_binding_mismatch');
    const current = validate(); if (hash(current) !== requestHash) fail('host_workspace_changed');
    if (signal.aborted) return { status: 'cancelled', model: route.model, text: '' };
    const envelope = snapshot(hostActionEnvelope(current));
    const result = await dispatch(Object.freeze({ envelope, request: snapshot(current), input, inputHash,
      requestedModel: route.model, signal }));
    const checked = validateWorkerResult(result, { request: current });
    if (!checked.ok || result.requestId !== current.requestId || result.runId !== current.runId || result.agentId !== current.agentId
        || (result.draining !== undefined && typeof result.draining !== 'boolean')) fail('invalid_host_result');
    return { status: result.status === 'completed' ? 'completed' : result.status === 'cancelled' ? 'cancelled' : 'failed',
      model: result.observedModel, text: result.outcome, usage: result.usage, draining: Boolean(result.draining) };
  };
}

// The injected host callback must use the existing subscription adapter and
// record its real-client result. There is no API fallback or automatic CLI run.
export function createSubscriptionBridge({ expectedInputHash, dispatch, toolProfile = 'files' }) {
  binding(expectedInputHash, dispatch);
  buildLeadArgs({ model: EXTERNAL_LEAD_MODEL, toolProfile }); // Reuse unchanged model/tool/safe-mode validation.
  return async ({ route, input, inputHash, signal }) => {
    if (route.kind !== 'claude-subscription' || route.model !== EXTERNAL_LEAD_MODEL || inputHash !== expectedInputHash || hash(input) !== expectedInputHash) fail('host_binding_mismatch');
    if (signal.aborted) return { status: 'cancelled', model: route.model, text: '' };
    return dispatch(Object.freeze({ envelope: snapshot({ kind: 'subscription_adapter_request', adapter: 'claude-code-subscription',
      model: EXTERNAL_LEAD_MODEL, toolProfile, inputHash, executed: false, requires_host_action: true }), input, inputHash, signal }));
  };
}
