#!/usr/bin/env node
// Explicit CLI entrypoint; no implicit execution, provider fallback or promotion.
import fs from 'node:fs';
import { parseArgs } from 'node:util';
import { ProjectOptimizer } from './controller.mjs';

const USAGE = 'Usage: node engine/addax.mjs <doctor|optimise-project> --config <private-plan.json> [--context-budget-chars <1..800000>]' ;

try {
  const { values, positionals } = parseArgs({ options: { config: { type: 'string' }, 'context-budget-chars': { type: 'string' }, help: { type: 'boolean' } }, allowPositionals: true });
  if (values.help) { process.stdout.write(USAGE + '\n'); }
  else {
    if (positionals.length !== 1 || !['doctor', 'optimise-project'].includes(positionals[0]) || !values.config) throw new Error('usage');
    const stat = fs.lstatSync(values.config);
    if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 4_000_000) throw new Error('invalid-plan-file');
    const config = JSON.parse(fs.readFileSync(values.config, 'utf8'));
    if (values['context-budget-chars'] !== undefined) {
      const text = values['context-budget-chars'];
      if (!/^[1-9][0-9]*$/.test(text) || !Number.isSafeInteger(Number(text)) || Number(text) > 800000) throw Object.assign(new Error(), { code: 'invalid_context_budget' });
      const limit = Number(text);
      if (config.contextBudgetChars !== undefined && config.contextBudgetChars !== limit) throw Object.assign(new Error(), { code: 'context_budget_conflict' });
      config.contextBudgetChars = limit;
    }
    const optimizer = new ProjectOptimizer(config);
    const controller = new AbortController();
    const abort = () => controller.abort(); process.once('SIGINT', abort); process.once('SIGTERM', abort);
    const result = positionals[0] === 'doctor' ? await optimizer.doctor() : await optimizer.optimize({ signal: controller.signal });
    process.removeListener('SIGINT', abort); process.removeListener('SIGTERM', abort);
    // Full traces/patches remain in explicit private state; public stdout is bounded metadata.
    const publicResult = positionals[0] === 'doctor' ? result : {
      status: result.status, runId: result.runId ?? null, planHash: result.planHash ?? null,
      generated_candidates: result.generated_candidates ?? 0, valid_candidates: result.valid_candidates ?? 0,
      accepted_candidates: 0, optimization_success: false, promotion: 'lead-review-required',
      draining: result.status === 'draining', readiness: result.readiness ?? null,
    };
    process.stdout.write(JSON.stringify(publicResult, null, 2) + '\n');
    if (!(result.ready === true || result.status === 'review-required')) process.exitCode = 2;
  }
} catch (error) {
  process.stdout.write(JSON.stringify({ status: 'blocked', error: error.code ?? 'engine-input-or-runtime-rejected', usage: USAGE, optimization_success: false }) + '\n');
  process.exitCode = 2;
}
