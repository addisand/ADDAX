# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Portable injected repository registry and owned disposable worktrees."""
from __future__ import annotations
from pathlib import Path
import hashlib
import re
import uuid
import json
import os
from .ports import runtime, git_command, ProcessSettlementUncertain

command = git_command


def _git(repo: Path, *args, check=True, timeout=60):
    cp = command(['git', '-C', str(repo), *args], capture_output=True, text=True, timeout=timeout)
    if check and cp.returncode:
        raise RuntimeError('trusted Git operation failed')
    return cp.stdout.strip()


def _id(path: Path):
    return hashlib.sha256(str(path).encode()).hexdigest()[:12]


def _repo(ref: str):
    repo = runtime().repo
    if ref not in {str(repo), repo.name, _id(repo)}:
        raise ValueError('repository not in injected registry')
    return repo


def preflight():
    rt = runtime()
    filters = command(['git', '-C', str(rt.repo), 'config', '--name-only', '--get-regexp', r'^filter\..*\.(clean|process)$'], text=True, capture_output=True)
    if filters.returncode != 1:
        raise RuntimeError('executable Git filters refused')
    if _git(rt.repo, 'rev-parse', 'HEAD') != rt.base_commit:
        raise RuntimeError('source head changed')
    if _git(rt.repo, 'status', '--porcelain=v1', '--ignore-submodules=all'):
        raise RuntimeError('dirty source baseline refused')
    if _git(rt.repo, 'rev-parse', '--is-shallow-repository') != 'false':
        raise RuntimeError('incomplete source history')
    if rt.sandbox is None or not rt.sandbox.doctor().get('ready'):
        raise RuntimeError('sandbox unavailable; no host fallback')
    return {'repo_id': _id(rt.repo), 'head': rt.base_commit, 'evaluator_sha256': rt.evaluator_hash}


def worktree_create(ref: str, label: str, base='HEAD'):
    repo = _repo(ref)
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,47}', label):
        raise ValueError('invalid worktree label')
    preflight()
    if base not in {'HEAD', runtime().base_commit}:
        raise ValueError('unreviewed base refused')
    token = uuid.uuid4().hex
    dst = runtime().worktrees / (label + '-' + token)
    branch = 'addax/' + label + '-' + token
    if dst.exists() or dst.is_symlink() or _git(repo, 'show-ref', '--verify', 'refs/heads/'+branch, check=False):
        raise RuntimeError('worktree creation identity occupied')
    rec = {'repo': _id(repo), 'worktree': str(dst), 'branch': branch, 'base': runtime().base_commit, 'owner': token}
    runtime().owned_worktrees[str(dst)] = rec
    journal = runtime().state/'attempts'/('worktree-intent-'+token+'.json')
    with journal.open('x') as f:
        json.dump(rec, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    try:
        _git(repo, 'worktree', 'add', '-b', branch, str(dst), runtime().base_commit, timeout=120)
        _worktree_identity(rec)
        return rec
    except ProcessSettlementUncertain:
        rec['unsettled'] = True
        raise
    except BaseException:
        release(rec)
        raise


def _worktree_identity(rec):
    """Registry + branch/base + canonical Git directory, never path alone."""
    path = Path(rec['worktree'])
    if rec.get('unsettled'):
        raise RuntimeError('worktree creation still draining')
    if path.is_symlink():
        raise RuntimeError('foreign worktree identity')
    records = _git(runtime().repo, 'worktree', 'list', '--porcelain').split('\n\n')
    entries = [dict(line.split(' ', 1) for line in block.splitlines() if ' ' in line) for block in records]
    matches = [row for row in entries if row.get('worktree') == str(path)]
    if not path.exists():
        if matches:
            raise RuntimeError('worktree registry settlement uncertain')
        return False
    if len(matches) != 1 or matches[0].get('branch') != 'refs/heads/'+rec['branch'] or matches[0].get('HEAD') != rec['base']:
        raise RuntimeError('foreign worktree registry identity')
    common = Path(_git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()
    expected = Path(_git(runtime().repo, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()
    if common != expected:
        raise RuntimeError('foreign worktree repository identity')
    return True


def release(rec):
    path = str(Path(rec['worktree']).absolute())
    owned = runtime().owned_worktrees.get(path)
    if owned != rec or not Path(path).is_relative_to(runtime().worktrees):
        raise RuntimeError('foreign worktree cleanup refused')
    if _worktree_identity(rec):
        _git(runtime().repo, 'worktree', 'remove', '--force', path)
    branch = _git(runtime().repo, 'rev-parse', '--verify', 'refs/heads/'+rec['branch'], check=False)
    if branch:
        if branch != rec['base']:
            raise RuntimeError('foreign worktree branch refused')
        _git(runtime().repo, 'branch', '-D', rec['branch'])
    runtime().owned_worktrees.pop(path, None)


def worktree_remove(ref, path):
    _repo(ref)
    rec = runtime().owned_worktrees.get(str(Path(path).absolute()))
    if not rec:
        raise RuntimeError('foreign worktree refused')
    release(rec)
    return {'removed': path}
