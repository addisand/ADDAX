import { createHash } from 'node:crypto';
import { admitCompositeEngine } from '../../engine/admission.mjs';

export class BoundaryError extends Error {
  constructor(code) { super(code); this.code = code; }
}
export const fail = code => { throw new BoundaryError(code); };
export function keys(value, allowed) {
  if (!value || Object.getPrototypeOf(value) !== Object.prototype || Object.keys(value).some(k => !allowed.includes(k))) fail('invalid_shape');
}
export function integer(value, min, max) {
  if (!Number.isSafeInteger(value) || value < min || value > max) fail('invalid_limit');
  return value;
}
export function identifier(value) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(value)) fail('invalid_id');
  return value;
}
export function canonical(value, depth = 0) {
  if (depth > 32) fail('input_depth');
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return JSON.stringify(value);
  if (typeof value === 'number' && Number.isFinite(value)) return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(v => canonical(v, depth + 1)).join(',')}]`;
  if (value && Object.getPrototypeOf(value) === Object.prototype) {
    return `{${Object.keys(value).sort().map(k => `${JSON.stringify(k)}:${canonical(value[k], depth + 1)}`).join(',')}}`;
  }
  fail('non_json_input');
}
export const hash = value => createHash('sha256').update(canonical(value)).digest('hex');
export function freeze(value) {
  if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); }
  return value;
}
export const snapshot = value => freeze(JSON.parse(canonical(value)));

// Positive admission is limited to the pinned recovered composite and reviewed
// port/controller bytes. Missing or altered provenance stays fail-closed.
export function admitEngine(options = {}) { return admitCompositeEngine(options); }
