#!/usr/bin/env python3
"""Read-only preflight, before state/worktree creation or provider requests."""
from pathlib import Path
import json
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
from addax_optimizer.admission import verify
from addax_optimizer.optimizer_sandbox import RootlessSandbox
from addax_optimizer.ports import git_command
from addax_optimizer.context_coverage import diagnose

try:
    config = json.loads(sys.stdin.buffer.readline(4_000_001))
    engine = verify()
    repo = Path(config['repo']).resolve(strict=True)
    def git(*args):
        cp = git_command(['git', '-C', str(repo), *args], capture_output=True, text=True, timeout=30)
        return cp.returncode, cp.stdout.strip()
    filters, _ = git('config', '--name-only', '--get-regexp', r'^filter\..*\.(clean|process)$')
    if filters != 1:
        raise ValueError('executable filters refused')
    code, head = git('rev-parse', '--verify', 'HEAD^{commit}')
    status_code, status = git('status', '--porcelain=v1', '--ignore-submodules=all')
    source = code == status_code == 0 and head == config['base_commit'] and not status
    context = diagnose(repo, config.get('context_seeds', config.get('context_required_sources', [])), config.get('context_budget_chars',800000), config.get('context_required_sources'))
    try:
        sandbox = RootlessSandbox(config['image_id'], Path(config['oracle']), config['cpus'], config['owner'], config['evaluator']['oracle_sha256']).doctor()
    except Exception as exc:
        sandbox = {'ready':False,'reason':type(exc).__name__}
    result = {'ready': engine['ready'] and sandbox['ready'] and source and context['ready'], 'context': context, 'engine': engine, 'sandbox': sandbox,
              'source': {'matches': source, 'head': head if code == 0 else None, 'dirty': bool(status)}, 'provider_calls': 0}
except Exception as exc:
    result = {'ready': False, 'reason': type(exc).__name__, 'provider_calls': 0}
print(json.dumps(result, sort_keys=True, separators=(',', ':')))
