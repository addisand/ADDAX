# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import json, re, statistics, math
from pathlib import Path
from . import evo_optimizer as evo, git_workbench as gitw, optimizer_sandbox as sand
from .ports import runtime, digest

def manifest(repo: Path):
    rt = runtime()
    if repo.resolve() != rt.repo or rt.evaluator_hash != digest(rt.evaluator):
        raise ValueError('frozen evaluator changed')
    return json.loads(json.dumps(rt.evaluator))

def safe_env(extra:dict|None)->dict:
    env={}
    for k,v in (extra or {}).items():
        if k not in {'CFLAGS','CXXFLAGS'}: raise ValueError('unapproved build env key')
        if not isinstance(v,str) or len(v)>2000 or '\x00' in v: raise ValueError('invalid env value')
        env[k]=v
    return env

def timed(sandbox:str, argv:list[str], env:dict, timeout:int)->dict:
    evo._cmd_ok(argv)
    if argv == ['addax-tool:xxhash-bench']:
        argv = ['/usr/bin/python3', '-I', '-S', '/addax-tools/xxhash_bench_wrapper.py']
    elif any(isinstance(x, str) and x.endswith('xxhash_bench_wrapper.py') for x in argv):
        raise ValueError('use the immutable addax-tool:xxhash-bench manifest reference, not a host wrapper path')
    r=sand.run(sandbox,argv,env,timeout)
    custom={}
    try:
        x=json.loads((r.get('stdout') or '').splitlines()[-1]); custom=x if isinstance(x,dict) else {}
    except Exception: pass
    reserved = {'wall_seconds_median', 'max_rss_kib_median', 'build_seconds_total', 'build_max_rss_kib',
                'artifact_bytes_total', 'artifact_count', 'host_wall_seconds_median'}
    if reserved.intersection(custom):
        raise ValueError('candidate metric collides with runner-owned measurement')
    if any(isinstance(v, (int, float)) and not math.isfinite(v) for v in custom.values()):
        raise ValueError('nonfinite benchmark metric')
    return {'argv':argv,'code':int(r.get('code',1)),'seconds':float(r.get('seconds',0)),
            'max_rss_kib':int(r.get('max_rss_kib',0)),'stdout':(r.get('stdout') or '')[-4000:],
            'stderr':(r.get('stderr') or '')[-4000:],'custom':custom,
            'host_elapsed_seconds':r.get('host_elapsed_seconds')}

def run_many(sandbox:str, commands:list, env:dict, timeout:int)->list[dict]:
    out=[]
    for cmd in commands:
        r=timed(sandbox,cmd,env,timeout); out.append(r)
        if r['code'] != 0: break
    return out

def artifact_metrics(wt:Path,m:dict)->dict:
    sizes=[]
    for rel in m.get('artifacts',[]):
        p=(wt/rel).resolve()
        if p.is_relative_to(wt) and p.is_file(): sizes.append(p.stat().st_size)
    return {'artifact_bytes_total':sum(sizes),'artifact_count':len(sizes)}

def evaluate(repo_ref:str,candidate_id:str,repeats:int=3,build_env:dict|None=None)->dict:
    repo=gitw._repo(repo_ref); rid=gitw._id(repo); m=manifest(repo)
    c=evo.db(); row=c.execute('select patch_path from candidates where id=? and repo_id=?',(candidate_id,rid)).fetchone()
    if not row: raise ValueError('candidate not found')
    patch=evo.candidate_patch(rid,candidate_id); wt_rec=gitw.worktree_create(repo_ref,'prog-'+candidate_id[:8]); wt=Path(wt_rec['worktree'])
    env=safe_env(build_env); rec={'candidate_id':candidate_id,'build_env':build_env or {},'sandbox':'rootless-podman'}; box=None
    try:
        evo.apply_patch(wt,patch)
        box=sand.start(wt)
        build=run_many(box,m['build'],env,int(m.get('build_timeout',600)))
        rec['build']=build
        if not build or build[-1]['code']!=0:
            c.execute('update candidates set status=?,error=?,tests=? where id=?',('build_failed','build/compile gate failed',json.dumps(build),candidate_id)); c.commit()
            rec['status']='build_failed'; return rec
        tests=run_many(box,m['tests'],env,int(m.get('test_timeout',300))); rec['tests']=tests
        if not tests or tests[-1]['code']!=0:
            c.execute('update candidates set status=?,error=?,tests=? where id=?',('test_failed','test gate failed',json.dumps(tests),candidate_id)); c.commit()
            rec['status']='test_failed'; return rec
        for cmd in m.get('warmup',[]):
            r=timed(box,cmd,env,int(m.get('benchmark_timeout',300)))
            if r['code']!=0: raise RuntimeError('warmup failed')
        bench=[]
        for _ in range(max(1,min(int(repeats),30))):
            for cmd in m['benchmarks']:
                r=timed(box,cmd,env,int(m.get('benchmark_timeout',300)))
                if r['code']!=0: raise RuntimeError('benchmark failed: '+r['stderr'][-500:])
                bench.append(r)
        metrics={'wall_seconds_median':statistics.median(x['seconds'] for x in bench),
                 'max_rss_kib_median':statistics.median(x['max_rss_kib'] for x in bench),
                 'build_seconds_total':sum(x['seconds'] for x in build),
                 'build_max_rss_kib':max((x['max_rss_kib'] for x in build),default=0)}
        for k in sorted({k for x in bench for k,v in x['custom'].items() if isinstance(v,(int,float))}):
            vals=[float(x['custom'][k]) for x in bench if k in x['custom']]
            if vals: metrics[k]=statistics.median(vals)
        metrics.update(artifact_metrics(wt,m))
        if all(isinstance(x.get('host_elapsed_seconds'), (int, float)) for x in bench):
            metrics['host_wall_seconds_median'] = statistics.median(x['host_elapsed_seconds'] for x in bench)
        rec.update({'status':'succeeded','metrics':metrics,'benchmarks':bench})
        c.execute('update candidates set status=?,metrics=?,tests=?,error=NULL where id=?',
                  ('succeeded',json.dumps(metrics,sort_keys=True),json.dumps(tests),candidate_id)); c.commit()
        out=evo._candidate_dir(rid,candidate_id)/'program-evaluation.json'
        out.write_text(json.dumps(rec,indent=2,sort_keys=True)+'\n')
        return rec
    except Exception as exc:
        c.execute('update candidates set status=?,error=? where id=?',('failed',str(exc)[:2000],candidate_id)); c.commit(); raise
    finally:
        if box: sand.stop(box)
        c.close()
        gitw.release(wt_rec)
