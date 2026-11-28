# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import hashlib, json, sqlite3, statistics, time, uuid
from pathlib import Path
from . import git_workbench as gitw
from .ports import runtime

def db():
    c = sqlite3.connect(runtime().state / 'optimizer.sqlite3', timeout=30)
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('''CREATE TABLE IF NOT EXISTS candidates(
      id TEXT PRIMARY KEY, repo_id TEXT NOT NULL, patch_sha256 TEXT NOT NULL,
      parents TEXT NOT NULL, status TEXT NOT NULL, created_ns INTEGER NOT NULL,
      metrics TEXT, tests TEXT, patch_path TEXT NOT NULL, error TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS candidate_bindings(
      id TEXT PRIMARY KEY, kind TEXT NOT NULL, base_commit TEXT NOT NULL, evaluator_sha256 TEXT NOT NULL)''')
    c.commit()
    return c


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(repo: Path):
    from .program_optimizer import manifest as program_manifest
    return program_manifest(repo)


def _candidate_dir(repo_id, cid):
    import re
    if not re.fullmatch(r'[0-9a-f]{12}', repo_id) or not re.fullmatch(r'[0-9a-f-]{36}', cid):
        raise ValueError('invalid candidate identity')
    p = runtime().state / 'candidates' / repo_id / cid
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def candidate_patch(repo_id, cid):
    c = db()
    try:
        row = c.execute('select patch_path,patch_sha256 from candidates where repo_id=? and id=?', (repo_id, cid)).fetchone()
        binding = c.execute('select kind,base_commit,evaluator_sha256 from candidate_bindings where id=?', (cid,)).fetchone()
    finally:
        c.close()
    if not row or not binding or binding[1:] != (runtime().base_commit, runtime().evaluator_hash):
        raise ValueError('candidate not found')
    p = Path(row[0])
    expected = _candidate_dir(repo_id, cid) / 'candidate.patch'
    if p != expected or p.is_symlink() or not p.is_file() or sha(p) != row[1]:
        raise ValueError('candidate archive identity/hash mismatch')
    return p


def validate_patch(worktree: Path, patch: Path):
    if not patch.is_file() or patch.is_symlink() or not 1 <= patch.stat().st_size <= 2_000_000:
        raise ValueError('bounded candidate patch required')
    cp = gitw.command(['git', '-C', str(worktree), 'apply', '--numstat', '-z', str(patch)], text=True, capture_output=True, timeout=60)
    if cp.returncode:
        raise ValueError('invalid candidate patch')
    rows = [row for row in cp.stdout.split('\x00') if row]
    if not rows:
        raise ValueError('candidate contains no changed source')
    for row in rows:
        fields = row.split('\t', 2)
        if len(fields) != 3 or fields[0] == '-' or fields[1] == '-':
            raise ValueError('binary/malformed candidate patch refused')
        runtime().validate_edit(fields[2])


def apply_patch(worktree: Path, patch: Path):
    if patch.is_file() and patch.stat().st_size == 0:
        c = db()
        try:
            row = c.execute('select c.id,b.kind from candidates c join candidate_bindings b on c.id=b.id where c.patch_path=?', (str(patch),)).fetchone()
        finally:
            c.close()
        if not row or row[1] != 'baseline' or candidate_patch(gitw._id(runtime().repo), row[0]) != patch:
            raise ValueError('empty proposal is not an optimization candidate')
        return
    validate_patch(worktree, patch)
    cp = gitw.command(['git', '-C', str(worktree), 'apply', '--index', '--whitespace=nowarn', str(patch)], text=True, capture_output=True, timeout=60)
    if cp.returncode:
        raise RuntimeError('candidate patch apply failed')
    for p in worktree.rglob('*'):
        if '.git' not in p.relative_to(worktree).parts and p.is_symlink():
            raise ValueError('candidate symlink refused')


def create_candidate(repo_ref, patch_path, parents=None):
    repo = gitw._repo(repo_ref)
    rid = gitw._id(repo)
    parents = list(parents or [])
    if len(parents) > 4 or len(set(parents)) != len(parents):
        raise ValueError('bounded unique ancestry required')
    for cid in parents:
        candidate_patch(rid, cid)
    src = Path(patch_path)
    validate_patch(repo, src)
    cid = str(uuid.uuid4())
    out = _candidate_dir(rid, cid) / 'candidate.patch'
    with out.open('xb') as f:
        f.write(src.read_bytes())
    c = db()
    try:
        c.execute('insert into candidates values(?,?,?,?,?,?,?,?,?,?)', (cid, rid, sha(out), json.dumps(parents), 'created', time.time_ns(), None, None, str(out), None))
        c.execute('insert into candidate_bindings values(?,?,?,?)', (cid, 'proposal', runtime().base_commit, runtime().evaluator_hash))
        c.commit()
    finally:
        c.close()
    return {'candidate_id': cid, 'repo_id': rid, 'patch': str(out), 'sha256': sha(out)}


def create_baseline(repo_ref):
    """Host-owned exact-HEAD witness; explicitly never a generated candidate."""
    repo = gitw._repo(repo_ref)
    gitw.preflight()
    rid, cid = gitw._id(repo), str(uuid.uuid4())
    out = _candidate_dir(rid, cid) / 'candidate.patch'
    with out.open('xb') as f:
        f.write(b'')
    c = db()
    try:
        c.execute('insert into candidates values(?,?,?,?,?,?,?,?,?,?)', (cid, rid, sha(out), '[]', 'created', time.time_ns(), None, None, str(out), None))
        c.execute('insert into candidate_bindings values(?,?,?,?)', (cid, 'baseline', runtime().base_commit, runtime().evaluator_hash))
        c.commit()
    finally:
        c.close()
    return {'candidate_id': cid, 'repo_id': rid, 'kind': 'baseline', 'generated': False, 'base_commit': runtime().base_commit}

def _cmd_ok(cmd):
    if not isinstance(cmd,list) or not cmd or len(cmd)>32: raise ValueError('command must be argv list')
    for x in cmd:
        if not isinstance(x,str) or not x or len(x)>500 or '\x00' in x: raise ValueError('invalid argv')
    return cmd

def _objectives(m):
    out=[]
    for x in m.get('objectives',[{'metric':'wall_seconds_median','goal':'min'}]):
        if x.get('goal') not in {'min','max'} or not isinstance(x.get('metric'),str): raise ValueError('invalid objective')
        out.append((x['metric'],x['goal']))
    return out

def pareto(repo_ref:str):
    repo=gitw._repo(repo_ref); rid=gitw._id(repo); m=manifest(repo); obj=_objectives(m)
    c=db(); rows=c.execute("select id,metrics from candidates where repo_id=? and status='succeeded'",(rid,)).fetchall(); c.close()
    vals=[(cid,json.loads(mm)) for cid,mm in rows]
    def dominates(a,b):
        better=False
        for metric,goal in obj:
            if metric not in a or metric not in b: return False
            if goal=='min':
                if a[metric]>b[metric]: return False
                better|=a[metric]<b[metric]
            else:
                if a[metric]<b[metric]: return False
                better|=a[metric]>b[metric]
        return better
    front=[]
    for cid,mx in vals:
        if not any(oid!=cid and dominates(om,mx) for oid,om in vals): front.append({'candidate_id':cid,'metrics':mx})
    return {'repo_id':rid,'objectives':[{'metric':x,'goal':g} for x,g in obj],'pareto':front,'evaluated':len(vals)}

def history(repo_ref:str,limit=50):
    repo=gitw._repo(repo_ref); rid=gitw._id(repo); c=db()
    rows=c.execute('select id,status,created_ns,metrics,parents,patch_sha256,error from candidates where repo_id=? order by created_ns desc limit ?',(rid,max(1,min(int(limit),500)))).fetchall(); c.close()
    return {'repo_id':rid,'candidates':[{'id':r[0],'status':r[1],'created_ns':r[2],'metrics':json.loads(r[3]) if r[3] else None,'parents':json.loads(r[4]),'patch_sha256':r[5],'error':r[6]} for r in rows]}
