#!/usr/bin/env node
// Inspect the registered original project. Network access is opt-in; never integrate.
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';

export const OFFICIAL_UPSTREAM = 'https://github.com/ethanplusai/codex-on-crack';
const REF = 'refs/remotes/upstream/main';
const USAGE = 'Usage: node scripts/upstream.mjs check [--repo <root>] [--fetch]';

class CheckError extends Error {
  constructor(code, message) { super(message); this.code = code; }
}

export function git(repo, args) {
  // Ignore caller Git redirections/config injection. Do not run hooks, monitors,
  // credential helpers, maintenance or implicit lazy fetches during inspection.
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('GIT_')));
  Object.assign(env, { GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null',
    GIT_TERMINAL_PROMPT: '0', GIT_ASKPASS: '/bin/false', GIT_NO_LAZY_FETCH: '1', LC_ALL: 'C' });
  const result = spawnSync('git', ['--no-optional-locks', '-C', repo,
    '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
    '-c', 'credential.helper=', '-c', 'protocol.allow=never', '-c', 'protocol.https.allow=always',
    ...args], { env, encoding: 'utf8', timeout: args[0] === 'fetch' ? 120_000 : 15_000, maxBuffer: 4 * 1024 * 1024 });
  if (result.error || result.signal) throw new CheckError('git_unavailable', 'Git did not complete within the bounded command limits.');
  return { status: result.status, stdout: result.stdout.trim() };
}

export function checkUpstream({ repo = '.', fetch = false } = {}, { run = git } = {}) {
  const root = fs.realpathSync(repo);
  const call = (...args) => run(root, args);
  const required = (...args) => {
    const result = call(...args);
    if (result.status !== 0) throw new CheckError('git_failed', `Git ${args[0]} failed; no integration was attempted.`);
    return result.stdout;
  };
  if (required('rev-parse', '--show-toplevel') !== root) throw new CheckError('not_repo_root', 'Pass the canonical repository root.');
  if (required('rev-parse', '--is-shallow-repository') !== 'false') throw new CheckError('incomplete_history', 'Ahead/behind inspection requires complete local history.');
  const partial = call('config', '--local', '--get', 'extensions.partialClone');
  if (partial.status !== 1) throw new CheckError('incomplete_history', 'Partial-clone inspection is refused to prevent implicit network reads.');
  const urls = call('config', '--local', '--get-all', 'remote.upstream.url');
  if (urls.status !== 0 || ![OFFICIAL_UPSTREAM, `${OFFICIAL_UPSTREAM}.git`].includes(urls.stdout)) {
    throw new CheckError('unregistered_upstream', 'Register the single official HTTPS upstream URL before checking.');
  }
  const effective = required('remote', 'get-url', 'upstream');
  // --get-url expands configuration only; it does not contact the remote.
  // Check the literal fetch URL too: overlapping rewrite rules can resolve a
  // registered .git URL safely while redirecting the suffix-free fetch URL.
  const fetchUrl = required('ls-remote', '--get-url', OFFICIAL_UPSTREAM);
  if (![OFFICIAL_UPSTREAM, `${OFFICIAL_UPSTREAM}.git`].includes(effective)
      || ![OFFICIAL_UPSTREAM, `${OFFICIAL_UPSTREAM}.git`].includes(fetchUrl)) {
    throw new CheckError('upstream_rewritten', 'The effective upstream URL differs from the registered official source.');
  }
  const symbolic = call('symbolic-ref', '-q', REF);
  if (symbolic.status !== 1) throw new CheckError('unsafe_tracking_ref', 'The upstream tracking ref must not be symbolic.');
  const before = required('rev-parse', '--verify', 'HEAD^{commit}');
  const branch = call('symbolic-ref', '--quiet', '--short', 'HEAD');
  if (![0, 1].includes(branch.status)) throw new CheckError('git_failed', 'Cannot inspect the checked-out branch.');
  // Status may invoke clean/process filters while refreshing content hashes.
  // Refuse those configurations before asking Git to read worktree content.
  const filters = call('config', '--name-only', '--get-regexp', '^filter\\..*\\.(clean|process)$');
  if (filters.status !== 1) throw new CheckError('executable_filters', 'Clean/process filter configurations are refused before worktree inspection.');
  const dirty = required('status', '--porcelain=v1', '--untracked-files=normal', '--ignore-submodules=all') !== '';
  if (fetch) {
    // A literal verified URL and one explicit refspec ignore remote fetch/prune/
    // mirror settings. No force, tags, FETCH_HEAD, submodules or auto-maintenance.
    required('fetch', '--no-tags', '--no-prune', '--no-prune-tags', '--no-write-fetch-head', '--no-write-commit-graph', '--no-auto-maintenance', '--no-recurse-submodules',
      OFFICIAL_UPSTREAM, `refs/heads/main:${REF}`);
  }
  if (required('rev-parse', '--verify', 'HEAD^{commit}') !== before) throw new CheckError('head_changed', 'HEAD changed concurrently; retry inspection.');
  const exists = call('show-ref', '--verify', '--quiet', REF);
  if (![0, 1].includes(exists.status)) throw new CheckError('git_failed', 'Cannot inspect the upstream tracking ref.');
  const result = { schema_version: 1, official_source: OFFICIAL_UPSTREAM, upstream_ref: REF,
    fetch_requested: fetch, fetched: fetch, head_commit: before, branch: branch.status === 0 ? branch.stdout : null,
    dirty, upstream_commit: null, merge_base: null, ahead: null, behind: null, relationship: 'missing',
    scope: 'Local commit graph only; no compatibility, release or acceptance verdict.' };
  if (exists.status === 1) return result;
  result.upstream_commit = required('rev-parse', '--verify', `${REF}^{commit}`);
  const counts = required('rev-list', '--left-right', '--count', `${before}...${result.upstream_commit}`).split(/\s+/).map(Number);
  if (counts.length !== 2 || !counts.every(Number.isSafeInteger)) throw new CheckError('git_failed', 'Invalid commit counts.');
  [result.ahead, result.behind] = counts;
  const base = call('merge-base', before, result.upstream_commit);
  if (![0, 1].includes(base.status)) throw new CheckError('git_failed', 'Cannot inspect common ancestry.');
  result.merge_base = base.status === 0 ? base.stdout : null;
  result.relationship = base.status === 1 ? 'unrelated' : result.ahead && result.behind ? 'diverged'
    : result.ahead ? 'ahead' : result.behind ? 'behind' : 'current';
  return result;
}

function main() {
  try {
    const { values, positionals } = parseArgs({ options: { repo: { type: 'string' }, fetch: { type: 'boolean' }, help: { type: 'boolean' } }, allowPositionals: true });
    if (values.help) { process.stdout.write(`${USAGE}\n`); return; }
    if (positionals.length !== 1 || positionals[0] !== 'check') throw new CheckError('usage', USAGE);
    process.stdout.write(`${JSON.stringify(checkUpstream({ repo: values.repo, fetch: values.fetch }), null, 2)}\n`);
  } catch (error) {
    process.stdout.write(`${JSON.stringify({ schema_version: 1, error: error.code ?? 'inspection_failed',
      message: error instanceof CheckError ? error.message : 'Inspection failed; check the repository and arguments.' })}\n`);
    process.exitCode = 2;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
