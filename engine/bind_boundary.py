#!/usr/bin/env python3
"""Explicit review-time binding of the existing Node permission/provider seam."""
from pathlib import Path
import argparse
import hashlib
import json

ROOT = Path(__file__).resolve().parent
FILES = [
    'scripts/native/contracts.mjs', 'scripts/native/executors.mjs', 'scripts/native/coordinator.mjs', 'scripts/native/bridges.mjs',
    'plugins/codex-on-crack/skills/crack/scripts/lib/lead-protocol.mjs',
    'plugins/codex-on-crack/skills/crack/scripts/lib/external-lead.mjs',
    'plugins/codex-on-crack/skills/crack/scripts/lib/plan.mjs',
    'plugins/codex-on-crack/skills/crack/scripts/lib/io.mjs',
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--write', action='store_true')
    a = parser.parse_args()
    rows = {}
    for rel in FILES:
        path = ROOT.parent
        for part in Path(rel).parts:
            path = path/part
            if path.is_symlink():
                raise ValueError('symlinked control boundary')
        rows[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    result = {'schema': 1, 'scope': 'Reviewed Node provider/coordinator/host-permission boundary', 'files': rows}
    target = ROOT/'BOUNDARY_PINS.json'
    if a.write:
        target.write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
    elif not target.exists() or json.loads(target.read_text()) != result:
        raise SystemExit('Node boundary missing or changed; review before explicitly rebinding.')
    print('Node boundary bound:', len(rows), 'files')


if __name__ == '__main__':
    main()
