# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import random, statistics
from pathlib import Path
from . import evo_optimizer as evo, git_workbench as gitw, program_optimizer as po, optimizer_sandbox as sand

def patch_for(rid, cid):
    return evo.candidate_patch(rid, cid)


def prepare(repo_ref, cid):
    repo = gitw._repo(repo_ref)
    rid = gitw._id(repo)
    m = po.manifest(repo)
    wt_rec = gitw.worktree_create(repo_ref, 'cmp-' + cid[:8])
    x = {'repo': repo, 'rid': rid, 'manifest': m, 'wt': Path(wt_rec['worktree']), 'wt_rec': wt_rec, 'box': None, 'env': {}}
    try:
        evo.apply_patch(x['wt'], patch_for(rid, cid))
        x['box'] = sand.start(x['wt'])
        x['build'] = po.run_many(x['box'], m['build'], {}, int(m.get('build_timeout', 600)))
        if not x['build'] or x['build'][-1]['code'] != 0:
            raise RuntimeError('comparison build gate failed')
        x['tests'] = po.run_many(x['box'], m['tests'], {}, int(m.get('test_timeout', 300)))
        if not x['tests'] or x['tests'][-1]['code'] != 0:
            raise RuntimeError('comparison test gate failed')
        for cmd in m.get('warmup', []):
            if po.timed(x['box'], cmd, {}, int(m.get('benchmark_timeout', 300)))['code'] != 0:
                raise RuntimeError('comparison warmup failed')
        return x
    except BaseException:
        cleanup(x)
        raise


def cleanup(x):
    if not x:
        return
    if x['box']:
        sand.stop(x['box'])
    gitw.release(x['wt_rec'])

def bootstrap_ratio(a:list[float],b:list[float],n:int=4000)->tuple[float,float,float]:
 rng=random.Random(42); vals=[]
 for _ in range(n):
  aa=[rng.choice(a) for _ in a]; bb=[rng.choice(b) for _ in b]
  vals.append(statistics.median(aa)/statistics.median(bb))
 vals.sort(); med=statistics.median(a)/statistics.median(b)
 return med,vals[int(.025*n)],vals[min(n-1,int(.975*n))]

def compare(repo_ref:str,baseline:str,candidate:str,repeats:int=31)->dict:
 a=b=None
 try:
  a=prepare(repo_ref,baseline); b=prepare(repo_ref,candidate); m=a['manifest']
  if len(m['benchmarks'])!=1: raise ValueError('interleaved compare currently requires one benchmark command')
  cmd=m['benchmarks'][0]; timeout=int(m.get('benchmark_timeout',300)); ar=[]; br=[]
  for i in range(max(5,min(repeats,101))):
   order=((a,ar),(b,br)) if i%2==0 else ((b,br),(a,ar))
   for x,out in order:
    r=po.timed(x['box'],cmd,x['env'],timeout)
    if r['code']!=0: raise RuntimeError('benchmark failure')
    out.append(r)
  at=[x['seconds'] for x in ar]; bt=[x['seconds'] for x in br]
  speed,lo,hi=bootstrap_ratio(at,bt)
  am=statistics.median(x['max_rss_kib'] for x in ar); bm=statistics.median(x['max_rss_kib'] for x in br)
  return {'schema':1,'baseline':baseline,'candidate':candidate,'repeats':len(ar),
          'baseline_wall_median':statistics.median(at),'candidate_wall_median':statistics.median(bt),
          'speedup':speed,'speedup_ci95':[lo,hi],'speed_improvement_confident':lo>1.01,
          'baseline_rss_kib_median':am,'candidate_rss_kib_median':bm,
          'rss_reduction_pct':(1-bm/am)*100 if am else 0,
          'baseline_samples':at,'candidate_samples':bt}
 finally:
  cleanup(b); cleanup(a)
