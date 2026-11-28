import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { checkUpstream, git, OFFICIAL_UPSTREAM } from '../scripts/upstream.mjs';

function fixture(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'addax-upstream-')));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const g = (...args) => execFileSync('git', ['-C', root, ...args], { encoding: 'utf8', env: { ...process.env, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' } }).trim();
  g('init', '-q', '-b', 'main');
  g('config', 'user.name', 'Fixture'); g('config', 'user.email', 'fixture@example.invalid'); g('config', 'commit.gpgsign', 'false');
  fs.writeFileSync(path.join(root, 'source.txt'), 'base\n');
  g('add', '.'); g('commit', '-qm', 'base');
  g('remote', 'add', 'upstream', OFFICIAL_UPSTREAM);
  const base = g('rev-parse', 'HEAD'); g('update-ref', 'refs/remotes/upstream/main', base);
  const commit = (text) => { fs.writeFileSync(path.join(root, 'source.txt'), text); g('add', '.'); g('commit', '-qm', text); return g('rev-parse', 'HEAD'); };
  const snapshot = () => ({ head: g('rev-parse', 'HEAD'), branch: g('symbolic-ref', 'HEAD'), status: g('status', '--porcelain'),
    refs: g('show-ref'), config: fs.readFileSync(path.join(root, '.git/config')), index: fs.readFileSync(path.join(root, '.git/index')),
    fetchHead: fs.existsSync(path.join(root, '.git/FETCH_HEAD')) });
  return { root, g, base, commit, snapshot };
}

test('offline current check uses real commit graph and preserves branch/config/index/worktree', t => {
  const f = fixture(t); const before = f.snapshot(); const commands = [];
  const result = checkUpstream({ repo: f.root }, { run: (repo, args) => {
    commands.push(args); assert.notEqual(args[0], 'fetch', 'default must never fetch');
    if (args[0] === 'ls-remote') assert.deepEqual(args, ['ls-remote', '--get-url', OFFICIAL_UPSTREAM]);
    return git(repo, args);
  } });
  assert.equal(result.relationship, 'current'); assert.equal(result.head_commit, f.base); assert.equal(result.upstream_commit, f.base);
  assert.equal(result.ahead, 0); assert.equal(result.behind, 0); assert.equal(result.fetched, false); assert.equal(result.dirty, false);
  assert.ok(commands.length > 5); assert.deepEqual(f.snapshot(), before);
});

test('ahead, behind and diverged are graph counts; dirty data stays untouched', t => {
  const f = fixture(t); const local = f.commit('local\n');
  assert.equal(checkUpstream({ repo: f.root }).relationship, 'ahead');
  f.g('checkout', '-qb', 'incoming', f.base); const incoming = f.commit('incoming\n');
  f.g('update-ref', 'refs/remotes/upstream/main', incoming); f.g('checkout', '-q', 'main');
  fs.writeFileSync(path.join(f.root, 'source.txt'), 'uncommitted custom work\n');
  fs.writeFileSync(path.join(f.root, 'private-untracked.txt'), 'retain\n');
  const before = f.snapshot(); const result = checkUpstream({ repo: f.root });
  assert.equal(result.relationship, 'diverged'); assert.equal(result.ahead, 1); assert.equal(result.behind, 1);
  assert.equal(result.merge_base, f.base); assert.equal(result.head_commit, local); assert.equal(result.dirty, true);
  assert.deepEqual(f.snapshot(), before); assert.equal(fs.readFileSync(path.join(f.root, 'source.txt'), 'utf8'), 'uncommitted custom work\n');
  f.g('checkout', '-q', '--', 'source.txt'); f.g('checkout', '-q', '--detach', f.base);
  const behind = checkUpstream({ repo: f.root }); assert.equal(behind.relationship, 'behind'); assert.equal(behind.branch, null);
});

test('missing local upstream history is reported without fetching', t => {
  const f = fixture(t); f.g('update-ref', '-d', 'refs/remotes/upstream/main');
  const result = checkUpstream({ repo: f.root }); assert.equal(result.relationship, 'missing'); assert.equal(result.behind, null); assert.equal(result.fetched, false);
});

test('explicit fetch is one literal official refspec and does not integrate dirty work', t => {
  const f = fixture(t); const incoming = f.commit('incoming\n'); f.g('reset', '--hard', f.base);
  fs.writeFileSync(path.join(f.root, 'source.txt'), 'preserved dirty draft\n'); const before = f.snapshot(); const fetches = [];
  // Offline transport double only: all inspection commands still use real Git.
  const result = checkUpstream({ repo: f.root, fetch: true }, { run: (repo, args) => {
    if (args[0] !== 'fetch') return git(repo, args);
    fetches.push(args); f.g('update-ref', 'refs/remotes/upstream/main', incoming); return { status: 0, stdout: '' };
  } });
  assert.deepEqual(fetches, [['fetch', '--no-tags', '--no-prune', '--no-prune-tags', '--no-write-fetch-head', '--no-write-commit-graph', '--no-auto-maintenance', '--no-recurse-submodules', OFFICIAL_UPSTREAM, 'refs/heads/main:refs/remotes/upstream/main']]);
  assert.equal(result.fetched, true); assert.equal(result.relationship, 'behind');
  const after = f.snapshot(); assert.equal(after.head, before.head); assert.equal(after.branch, before.branch);
  assert.deepEqual(after.config, before.config); assert.deepEqual(after.index, before.index); assert.equal(after.status, before.status); assert.equal(after.fetchHead, false);
});

test('fetch failures are explicit and do not merge or retry another source', t => {
  const f = fixture(t); const before = f.snapshot(); let count = 0;
  assert.throws(() => checkUpstream({ repo: f.root, fetch: true }, { run: (repo, args) => {
    if (args[0] === 'fetch') { count++; return { status: 1, stdout: '' }; } return git(repo, args);
  } }), error => error.code === 'git_failed');
  assert.equal(count, 1); assert.deepEqual(f.snapshot(), before);
});

test('unregistered, multiple, rewritten and symbolic upstreams fail before any fetch', t => {
  const f = fixture(t); const neverFetch = (repo, args) => { assert.notEqual(args[0], 'fetch'); return git(repo, args); };
  f.g('remote', 'set-url', 'upstream', 'https://example.invalid/other');
  assert.throws(() => checkUpstream({ repo: f.root, fetch: true }, { run: neverFetch }), e => e.code === 'unregistered_upstream');
  f.g('remote', 'set-url', 'upstream', OFFICIAL_UPSTREAM); f.g('config', '--add', 'remote.upstream.url', OFFICIAL_UPSTREAM);
  assert.throws(() => checkUpstream({ repo: f.root }), e => e.code === 'unregistered_upstream');
  f.g('config', '--unset-all', 'remote.upstream.url'); f.g('config', 'remote.upstream.url', OFFICIAL_UPSTREAM);
  f.g('config', 'url.https://example.invalid/.insteadOf', OFFICIAL_UPSTREAM);
  assert.throws(() => checkUpstream({ repo: f.root, fetch: true }, { run: neverFetch }), e => e.code === 'upstream_rewritten');
  f.g('remote', 'set-url', 'upstream', `${OFFICIAL_UPSTREAM}.git`);
  f.g('config', `url.${OFFICIAL_UPSTREAM}.git.insteadOf`, `${OFFICIAL_UPSTREAM}.git`);
  assert.equal(f.g('remote', 'get-url', 'upstream'), `${OFFICIAL_UPSTREAM}.git`);
  assert.throws(() => checkUpstream({ repo: f.root, fetch: true }, { run: neverFetch }), e => e.code === 'upstream_rewritten');
  f.g('config', '--remove-section', 'url.https://example.invalid/'); f.g('config', '--remove-section', `url.${OFFICIAL_UPSTREAM}.git`);
  f.g('symbolic-ref', 'refs/remotes/upstream/main', 'refs/heads/main');
  assert.throws(() => checkUpstream({ repo: f.root, fetch: true }, { run: neverFetch }), e => e.code === 'unsafe_tracking_ref');
});

test('shallow and partial histories fail closed; CLI never accepts merge/reset/URL commands', t => {
  const f = fixture(t); fs.writeFileSync(path.join(f.root, '.git/shallow'), `${f.base}\n`);
  assert.throws(() => checkUpstream({ repo: f.root }), e => e.code === 'incomplete_history');
  fs.unlinkSync(path.join(f.root, '.git/shallow')); f.g('config', 'extensions.partialClone', 'upstream');
  assert.throws(() => checkUpstream({ repo: f.root }), e => e.code === 'incomplete_history');
  const cli = fileURLToPath(new URL('../scripts/upstream.mjs', import.meta.url));
  for (const args of [['merge'], ['check', '--remote', 'evil'], ['check', '--repo', f.root, '--reset']]) {
    const r = spawnSync(process.execPath, [cli, ...args], { encoding: 'utf8' }); assert.equal(r.status, 2); assert.ok(JSON.parse(r.stdout).error);
  }
});

test('offline CLI ignores inherited Git redirection and does not execute a configured monitor', t => {
  const f = fixture(t); const marker = path.join(f.root, 'monitor-ran');
  const monitor = path.join(f.root, '.git/monitor'); fs.writeFileSync(monitor, `#!/bin/sh\ntouch '${marker}'\n`, { mode: 0o700 });
  f.g('config', 'core.fsmonitor', monitor);
  const cli = fileURLToPath(new URL('../scripts/upstream.mjs', import.meta.url));
  const r = spawnSync(process.execPath, [cli, 'check', '--repo', f.root], { encoding: 'utf8', env: { ...process.env, GIT_DIR: '/not-a-repository', GIT_CONFIG_COUNT: '1', GIT_CONFIG_KEY_0: 'remote.upstream.url', GIT_CONFIG_VALUE_0: 'https://example.invalid' } });
  assert.equal(r.status, 0, r.stdout); assert.equal(JSON.parse(r.stdout).relationship, 'current'); assert.equal(fs.existsSync(marker), false);
});

test('dirty repositories with clean/process filters are refused before content inspection or fetch', t => {
  for (const kind of ['clean', 'process']) {
    const f = fixture(t), marker = path.join(f.root, `filter-${kind}-ran`);
    fs.writeFileSync(path.join(f.root, '.gitattributes'), 'source.txt filter=unsafe\n');
    fs.writeFileSync(path.join(f.root, 'source.txt'), 'dirty custom content\n');
    const filter = path.join(f.root, '.git/filter.mjs');
    fs.writeFileSync(filter, `import fs from 'node:fs'; fs.writeFileSync(${JSON.stringify(marker)},'executed'); process.stdin.pipe(process.stdout);`);
    f.g('config', `filter.unsafe.${kind}`, `${process.execPath} ${filter}`);
    const paths = ['source.txt', '.gitattributes', '.git/config', '.git/index', '.git/HEAD'];
    const before = paths.map(p => fs.readFileSync(path.join(f.root, p)));
    for (const fetch of [false, true]) {
      assert.throws(() => checkUpstream({ repo: f.root, fetch }, { run: (repo, args) => {
        assert.notEqual(args[0], 'status'); assert.notEqual(args[0], 'fetch'); return git(repo, args);
      } }), e => e.code === 'executable_filters');
    }
    assert.equal(fs.existsSync(marker), false);
    assert.deepEqual(paths.map(p => fs.readFileSync(path.join(f.root, p))), before);
  }
});
