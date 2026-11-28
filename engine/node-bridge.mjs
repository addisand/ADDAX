// Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
// Trusted Node controller -> owned isolated Python process -> provider registry.
import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import os from 'node:os';
import { snapshot, hash, fail } from '../scripts/native/contracts.mjs';
import { verifyEngine } from './admission.mjs';

const ENTRY = fileURLToPath(new URL('./worker.py', import.meta.url));
const OPERATIONS = new Set(['doctor', 'baseline', 'generate', 'crossover', 'evaluate', 'compare', 'compiler', 'critic', 'history']);

export function runPythonJob(envelope, { registry, signal, onEvidence = () => {}, onSpawn = () => {}, python = '/usr/bin/python3' } = {}) {
  if (!verifyEngine().ready) fail('engine_provenance_unbound');
  if (!OPERATIONS.has(envelope.operation) || !path.isAbsolute(python)) fail('invalid_engine_job');
  const input = snapshot(envelope);
  if (Buffer.byteLength(JSON.stringify(input)) > 4_000_000) fail('engine_input_budget');
  if (signal?.aborted) return Promise.resolve({ status: 'cancelled', draining: false });
  return new Promise(resolve => {
    const child = spawn(python, ['-B', '-I', '-S', ENTRY], { cwd: path.dirname(ENTRY), stdio: ['pipe', 'pipe', 'pipe'],
      env: { PATH: '/usr/bin:/bin', LANG: 'C.UTF-8', HOME: os.homedir(), XDG_RUNTIME_DIR: `/run/user/${process.getuid()}` } });
    let buffer = Buffer.alloc(0), stderrBytes = 0, final = null, invalid = false, remoteDrain = false, killTimer = null;
    const pending = new Set();
    let activeRequest = false;
    const providerAbort = new AbortController();
    const stop = () => {
      providerAbort.abort();
      child.kill('SIGTERM'); // Only this owned ChildProcess handle is ever signalled.
      killTimer ??= setTimeout(() => child.kill('SIGKILL'), 10_000);
    };
    signal?.addEventListener('abort', stop, { once: true });
    const rejectProtocol = () => { invalid = true; stop(); };
    child.stderr.on('data', data => { stderrBytes += data.length; if (stderrBytes > 64000) rejectProtocol(); });
    const handle = async message => {
      if (message.type === 'result') {
        if (final || activeRequest || !['completed', 'failed', 'cancelled'].includes(message.status) || typeof message.draining !== 'boolean') return rejectProtocol();
        final = message; return;
      }
      if (message.type !== 'provider_request' || activeRequest || final || !/^[a-f0-9]{32}$/.test(message.requestId ?? '')) return rejectProtocol();
      const binding = Object.hasOwn(input.config.roles, message.role) ? input.config.roles[message.role] : null;
      if (!binding || !registry) return rejectProtocol();
      const check = registry.doctor(binding.route);
      if (!check.available || check.model !== binding.model) return rejectProtocol();
      activeRequest = true;
      let result;
      try {
        result = await registry.execute(binding.route, message.input, { signal: providerAbort.signal });
        remoteDrain ||= result.draining;
        onEvidence(snapshot({ pid: child.pid, role: message.role, requestId: message.requestId, evidence: result.evidence }));
      } catch (error) {
        result = { status: 'failed', text: null, evidence: { observedModel: null, error: error.code ?? 'provider_boundary_failed' } };
      }
      activeRequest = false;
      if (!child.stdin.destroyed) child.stdin.write(JSON.stringify({ type: 'provider_result', requestId: message.requestId,
        result: { status: result.status, text: result.text, model: result.evidence.observedModel, evidence: result.evidence } }) + '\n');
    };
    child.stdout.on('data', data => {
      buffer = Buffer.concat([buffer, data]);
      if (buffer.length > 4_000_000) return rejectProtocol();
      let at;
      while ((at = buffer.indexOf(10)) !== -1) {
        const line = buffer.subarray(0, at).toString('utf8'); buffer = buffer.subarray(at + 1);
        let message;
        try { message = JSON.parse(line); } catch { rejectProtocol(); continue; }
        const promise = handle(message).catch(rejectProtocol);
        pending.add(promise); promise.finally(() => pending.delete(promise));
      }
    });
    child.stdin.on('error', () => {}); // Child exit is handled below; never log input/source/credentials.
    child.once('spawn', () => { try { onSpawn(child.pid); } catch { rejectProtocol(); } });
    child.once('error', () => { invalid = true; });
    child.once('close', async (code, exitSignal) => {
      providerAbort.abort();
      clearTimeout(killTimer); signal?.removeEventListener('abort', stop);
      await Promise.allSettled([...pending]);
      const valid = !invalid && !buffer.length && final && (code === 0 || final.status !== 'completed');
      const result = valid ? final : { status: signal?.aborted ? 'cancelled' : 'failed', error: 'engine_process_or_protocol_failed' };
      resolve(snapshot({ status: result.status, draining: Boolean(result.draining || remoteDrain || (!valid && child.pid)),
        value: result.result ?? null, evidence: { pid: child.pid ?? null, inputHash: hash(input), code, exitSignal,
          protocolValid: Boolean(valid), stderrBytes, remoteSettlement: remoteDrain ? 'unknown' : 'settled',
          ...(result.error ? { error: result.error } : {}) } }));
    });
    child.stdin.write(JSON.stringify(input) + '\n');
  });
}
