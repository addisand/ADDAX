#!/usr/bin/env python3
"""Trusted isolated entrypoint: python3 -I -S engine/worker.py."""
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.pycache_prefix = '/dev/null'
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
from addax_optimizer.worker import main
raise SystemExit(main())
