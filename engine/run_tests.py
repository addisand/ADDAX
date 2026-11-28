#!/usr/bin/env python3
"""Isolated stdlib-only engine unit/conformance runner."""
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.pycache_prefix = '/dev/null'
ROOT = Path(__file__).resolve().parent
# Load the verifier as an explicit source file before importing any package.
# -I -S excludes the engine directory until the complete runtime inventory binds.
import runpy
_engine_root = Path(__file__).resolve().parent
_admitted = runpy.run_path(str(_engine_root/'addax_optimizer/admission.py'))['verify'](_engine_root)
if not _admitted['ready']:
    import json
    print(json.dumps({'ready': False, 'error': 'engine_provenance_unbound', 'draining': False}))
    raise SystemExit(2)
sys.path.append(str(_engine_root))
from addax_optimizer.admission import verify

if not verify()['ready']:
    raise SystemExit('Engine inventory must be reviewed/bound before testing.')
suite = unittest.defaultTestLoader.discover(str(ROOT/'tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
