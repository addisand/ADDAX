# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Fail-closed provenance and installed port-byte admission; no automatic repair."""
from pathlib import Path
import hashlib
import json

ENGINE_ID = 'addax-composite-20260916'
SNAPSHOT = '2b39afb1c0d85416db7607f6ae7686d54d2062e6578f82cddf1831d189a2d430'
SOURCE_PINS = {
    'tools/evo_optimizer.py': '877e80ccd473e7734730e15d18ae15927094daefcc30da472373f30bc8604148',
    'tools/evo_llm_mutator.py': '7dd8c0560509cfb7d4cdb841892264fdbca6b3dda517377f067797e1f8405f20',
    'tools/evo_goal.py': 'e8f045434a40fa111afe7be2a25154ac267731e9358c0b476502362bf0aed58e',
    'tools/evo_triad.py': '1536a1c39d89206942cd87de726f76e99149dffd22a336f7560572f11854a2b5',
    'tools/program_optimizer.py': '4488d7af26520eb4b1beb8d6eb9d9d9c68410d13f55b4d2d9b61daf5e1c8473e',
    'tools/program_llm_mutator.py': '20e7e306b71cb9a4d3c46409409f657907b8fc9ad9a5f218b1a2bafd41cb23b1',
    'tools/optimizer_sandbox.py': 'a07a2c232677b4d843de10ee25ff6c9ae8f814fb733f8128766a7aa5789d89d9',
    'tools/git_workbench.py': '5c744f91314d27cffd6cc624d4691d2d4860d14a364f849c1025a36f82cf8b12',
    'tools/repo_context.py': '922cab471ecbf1c2a9787adba128cb276b31b257b2e93e3cd666cf74247eefa0',
    'tools/compiler_autotune.py': 'fe6e061e215c53c16cd0347312958112f939a20a4958ffce7628e5e0d03a2130',
    'tools/program_compare.py': '47320738d12208df2dcfba0c56e96e3da4f4859a4db45d08602c0e8f5e905826',
    'tools/xxhash_bench_wrapper.py': 'd9b68f66a07507b953b211140648bc38a7d1bf3f68d663f3dd0f1abc9cc50652',
    'sandbox/optimizer/Containerfile': '5782a3805ce268fe2cd92084bd74f27a96c455674e784fd0a79fe32e49c6de00',
    'sandbox/optimizer/ol-run.py': '59ff08af7b2f89b59c11c14881723ba05cb721ef4fb3adeb242cc1b249ba1cca',
}


def verify(root=None):
    root = Path(root) if root else Path(__file__).resolve().parents[1]
    try:
        provenance = json.loads((root/'SOURCE_PROVENANCE.json').read_text())
        if provenance['source_snapshot_sha256'] != SNAPSHOT or {k: v['sha256'] for k, v in provenance['sources'].items()} != SOURCE_PINS:
            raise ValueError('source lineage differs')
        rows = (root/'PORT_MANIFEST.sha256').read_text().splitlines()
        if len(rows) < 15 or len(set(rows)) != len(rows):
            raise ValueError('empty or duplicate port inventory')
        names = set()
        for row in rows:
            expected, rel = row.split('  ', 1)
            if not rel or Path(rel).is_absolute() or '..' in Path(rel).parts or rel in names:
                raise ValueError('invalid port inventory path')
            names.add(rel)
            current = root
            for part in Path(rel).parts:
                current = current/part
                if current.is_symlink():
                    raise ValueError('symlinked admitted source')
            if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != expected:
                raise ValueError('port bytes differ')
        required = {f'addax_optimizer/{name}.py' for name in ['__init__', 'admission', 'ports', 'worker', 'git_workbench', 'evo_optimizer',
                    'evo_llm_mutator', 'evo_goal', 'evo_triad', 'program_optimizer', 'program_llm_mutator', 'program_compare',
                    'compiler_autotune', 'optimizer_sandbox', 'sandbox_runner', 'xxhash_bench_wrapper']}
        if not required.issubset(names) or 'SOURCE_PROVENANCE.json' not in names:
            raise ValueError('incomplete engine inventory')
        actual = set()
        for p in root.rglob('*'):
            if p.relative_to(root).as_posix() == 'PORT_MANIFEST.sha256':
                if p.is_symlink() or not p.is_file():
                    raise ValueError('nonregular port inventory')
                continue
            if p.is_symlink():
                raise ValueError('symlink in engine tree')
            if '__pycache__' in p.relative_to(root).parts:
                if p.is_dir() or (p.is_file() and p.suffix == '.pyc'):
                    continue
                raise ValueError('non-bytecode inert cache artifact')
            if p.is_file():
                if not (p.suffix in {'.py', '.mjs', '.json', '.md', '.c', '.h'} or p.name in {'LICENSE', 'Containerfile'}):
                    raise ValueError('unsupported runtime artifact')
                actual.add(p.relative_to(root).as_posix())
            elif not p.is_dir():
                raise ValueError('nonregular engine artifact')
        if names != actual:
            raise ValueError('unlisted or missing engine source')
        return {'ready': True, 'engine_id': ENGINE_ID, 'source_snapshot_sha256': SNAPSHOT,
                'port_manifest_sha256': hashlib.sha256((root/'PORT_MANIFEST.sha256').read_bytes()).hexdigest(), 'files': len(rows)}
    except (OSError, ValueError, KeyError, TypeError):
        return {'ready': False, 'engine_id': ENGINE_ID, 'reason': 'engine-provenance-or-port-bytes-unbound'}
