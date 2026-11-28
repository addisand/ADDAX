// Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const SNAPSHOT = '2b39afb1c0d85416db7607f6ae7686d54d2062e6578f82cddf1831d189a2d430';
const SOURCE_PINS = Object.freeze({
  "tools/evo_optimizer.py": "877e80ccd473e7734730e15d18ae15927094daefcc30da472373f30bc8604148",
  "tools/evo_llm_mutator.py": "7dd8c0560509cfb7d4cdb841892264fdbca6b3dda517377f067797e1f8405f20",
  "tools/evo_goal.py": "e8f045434a40fa111afe7be2a25154ac267731e9358c0b476502362bf0aed58e",
  "tools/evo_triad.py": "1536a1c39d89206942cd87de726f76e99149dffd22a336f7560572f11854a2b5",
  "tools/program_optimizer.py": "4488d7af26520eb4b1beb8d6eb9d9d9c68410d13f55b4d2d9b61daf5e1c8473e",
  "tools/program_llm_mutator.py": "20e7e306b71cb9a4d3c46409409f657907b8fc9ad9a5f218b1a2bafd41cb23b1",
  "tools/optimizer_sandbox.py": "a07a2c232677b4d843de10ee25ff6c9ae8f814fb733f8128766a7aa5789d89d9",
  "tools/git_workbench.py": "5c744f91314d27cffd6cc624d4691d2d4860d14a364f849c1025a36f82cf8b12",
  "tools/repo_context.py": "922cab471ecbf1c2a9787adba128cb276b31b257b2e93e3cd666cf74247eefa0",
  "tools/compiler_autotune.py": "fe6e061e215c53c16cd0347312958112f939a20a4958ffce7628e5e0d03a2130",
  "tools/program_compare.py": "47320738d12208df2dcfba0c56e96e3da4f4859a4db45d08602c0e8f5e905826",
  "tools/xxhash_bench_wrapper.py": "d9b68f66a07507b953b211140648bc38a7d1bf3f68d663f3dd0f1abc9cc50652",
  "sandbox/optimizer/Containerfile": "5782a3805ce268fe2cd92084bd74f27a96c455674e784fd0a79fe32e49c6de00",
  "sandbox/optimizer/ol-run.py": "59ff08af7b2f89b59c11c14881723ba05cb721ef4fb3adeb242cc1b249ba1cca"
});

const digest = value => createHash('sha256').update(value).digest('hex');
const selected = rel => ['.py', '.mjs', '.json', '.md', '.c', '.h'].includes(path.extname(rel)) || ['LICENSE', 'Containerfile'].includes(path.basename(rel));
const BOUNDARY = [
  'scripts/native/contracts.mjs', 'scripts/native/executors.mjs', 'scripts/native/coordinator.mjs', 'scripts/native/bridges.mjs',
  'plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs', 'plugins/codex-on-crack/skills/crack/scripts/lib/external-lead.mjs',
  'plugins/codex-on-crack/skills/crack/scripts/lib/plan.mjs', 'plugins/codex-on-crack/skills/crack/scripts/lib/io.mjs',
];

export function verifyEngine(root = ROOT) {
  try {
    const provenance = JSON.parse(fs.readFileSync(path.join(root, 'SOURCE_PROVENANCE.json'), 'utf8'));
    if (provenance.source_snapshot_sha256 !== SNAPSHOT || Object.keys(provenance.sources).length !== Object.keys(SOURCE_PINS).length
        || Object.entries(SOURCE_PINS).some(([name, sha]) => provenance.sources[name]?.sha256 !== sha)) throw new Error('lineage');
    const bytes = fs.readFileSync(path.join(root, 'PORT_MANIFEST.sha256'));
    const lines = bytes.toString('utf8').trim().split('\n'); const names = new Set();
    if (lines.length < 15) throw new Error('empty');
    for (const line of lines) {
      const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
      if (!match) throw new Error('format');
      const [, expected, rel] = match;
      if (path.isAbsolute(rel) || rel.split('/').some(p => !p || p === '..' || p === '.') || names.has(rel)) throw new Error('path');
      names.add(rel); let current = root;
      for (const component of rel.split('/')) { current = path.join(current, component); if (fs.lstatSync(current).isSymbolicLink()) throw new Error('symlink'); }
      if (!fs.statSync(current).isFile() || digest(fs.readFileSync(current)) !== expected) throw new Error('bytes');
    }
    const runtimeModules = ['__init__', 'admission', 'ports', 'worker', 'git_workbench', 'evo_optimizer', 'evo_llm_mutator', 'evo_goal', 'evo_triad',
      'program_optimizer', 'program_llm_mutator', 'program_compare', 'compiler_autotune', 'optimizer_sandbox', 'sandbox_runner', 'xxhash_bench_wrapper'];
    if ([...runtimeModules.map(name => `addax_optimizer/${name}.py`), 'worker.py', 'doctor.py', 'controller.mjs', 'node-bridge.mjs', 'SOURCE_PROVENANCE.json', 'LICENSE'].some(name => !names.has(name))) throw new Error('missing-runtime');
    const actual = new Set();
    const walk = rel => {
      const full = path.join(root, rel), stat = fs.lstatSync(full);
      if (stat.isSymbolicLink()) throw new Error('symlink');
      if (stat.isDirectory()) { for (const name of fs.readdirSync(full)) walk(rel ? rel + '/' + name : name); }
      else if (rel !== 'PORT_MANIFEST.sha256') {
        if (!stat.isFile()) throw new Error('nonregular');
        if (rel.split('/').includes('__pycache__')) {
          if (path.extname(rel) !== '.pyc') throw new Error('non-bytecode-cache');
        } else { if (!selected(rel)) throw new Error('unsupported-runtime'); actual.add(rel); }
      }
    };
    walk('');
    if (actual.size !== names.size || [...actual].some(name => !names.has(name))) throw new Error('unlisted');
    const boundary = JSON.parse(fs.readFileSync(path.join(root, 'BOUNDARY_PINS.json'), 'utf8'));
    if (Object.keys(boundary.files).length !== BOUNDARY.length) throw new Error('boundary-list');
    for (const rel of BOUNDARY) {
      let current = path.dirname(root);
      for (const component of rel.split('/')) { current = path.join(current, component); if (fs.lstatSync(current).isSymbolicLink()) throw new Error('boundary-symlink'); }
      if (digest(fs.readFileSync(current)) !== boundary.files[rel]) throw new Error('boundary-bytes');
    }
    return { ready: true, engineId: 'addax-composite-20260916', sourceSnapshotSha256: SNAPSHOT,
      portManifestSha256: digest(bytes), boundaryFiles: BOUNDARY.length, files: names.size };
  } catch { return { ready: false, reason: 'engine-provenance-or-port-bytes-unbound' }; }
}

export function admitCompositeEngine(options = {}) {
  if (!options || Object.keys(options).some(key => key !== 'root')) throw Object.assign(new Error('invalid_engine_admission'), { code: 'invalid_engine_admission' });
  const result = verifyEngine(options.root ?? ROOT);
  if (!result.ready) throw Object.assign(new Error('engine_provenance_unbound'), { code: 'engine_provenance_unbound' });
  return Object.freeze(result);
}
