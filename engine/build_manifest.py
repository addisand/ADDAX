#!/usr/bin/env python3
"""Explicit inventory generation after review; default is read-only checking."""
from pathlib import Path
import argparse
import hashlib
import sys

ROOT = Path(__file__).resolve().parent


def inventory():
    rows = []
    for p in sorted(ROOT.rglob('*')):
        if p.relative_to(ROOT).as_posix() == 'PORT_MANIFEST.sha256':
            if p.is_symlink() or not p.is_file():
                raise ValueError('nonregular port inventory')
            continue
        if p.is_symlink():
            raise ValueError('symlink in engine package')
        if '__pycache__' in p.relative_to(ROOT).parts:
            if p.is_dir() or (p.is_file() and p.suffix == '.pyc'):
                continue  # Entrypoints disable bytecode reads via pycache_prefix.
            raise ValueError('non-bytecode artifact in inert cache')
        if not (p.is_dir() or p.is_file()):
            raise ValueError('nonregular engine artifact')
        if p.is_file() and not (p.suffix in {'.py', '.mjs', '.json', '.md', '.c', '.h'} or p.name in {'LICENSE', 'Containerfile'}):
            raise ValueError('unsupported runtime artifact; cannot bless via inventory generation')
        if p.is_file() and (p.suffix in {'.py', '.mjs', '.json', '.md', '.c', '.h'} or p.name in {'LICENSE', 'Containerfile'}):
            rows.append(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.relative_to(ROOT).as_posix())
    return '\n'.join(rows) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    expected = inventory()
    target = ROOT/'PORT_MANIFEST.sha256'
    if args.write:
        target.write_text(expected)
    elif not target.exists() or target.read_text() != expected:
        print('Engine inventory missing or stale; review source and explicitly regenerate.', file=sys.stderr)
        return 2
    print('Engine inventory valid:', len(expected.splitlines()), 'files')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
