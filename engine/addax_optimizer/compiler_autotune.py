# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import json, random, statistics, sqlite3, time, uuid
from pathlib import Path
from . import program_optimizer as prog, optimizer_sandbox as sand
from . import git_workbench as gitw
from .ports import runtime

GENES={
 'opt':['-O2','-O3','-Ofast'],
 'cpu':['','-march=native'],
 'lto':['','-flto'],
 'misc':['','-fno-plt'],
}

BASE='-std=c11 -Wall -Wextra -Werror'

def flags(g): return ' '.join([g['opt'],g['cpu'],g['lto'],g['misc'],BASE]).replace('  ',' ').strip()

def key(g): return tuple(g[k] for k in ('opt','cpu','lto','misc'))

def score(rec):
 m=rec.get('metrics') or {}
 if rec.get('status')!='succeeded': return float('inf')
 return float(m.get('wall_seconds_median',1e9)) + float(m.get('max_rss_kib_median',0))/1e9 + float(m.get('artifact_bytes_total',0))/1e12

def random_genome(rng): return {k:rng.choice(v) for k,v in GENES.items()}

def crossover(a,b,rng): return {k:(a[k] if rng.random()<0.5 else b[k]) for k in GENES}

def mutate(g,rng,p=.25):
 out=dict(g)
 for k,vals in GENES.items():
  if rng.random()<p: out[k]=rng.choice(vals)
 return out

def evolve(repo_ref:str,population:int=8,generations:int=3,repeats:int=5,seed:int=68):
 if not 1<=population<=24 or not 1<=generations<=32: raise ValueError('bounded compiler population/generations required')
 rng=random.Random(seed); pop=[]; seen=set(); history=[]
 while len(pop)<population:
  g=random_genome(rng)
  if key(g) not in seen: seen.add(key(g)); pop.append(g)
 for gen in range(generations):
  results=[]
  for g in pop:
   r=eval_genome(repo_ref,g,gen,repeats); save(r); history.append(r); results.append(r)
  good=sorted([r for r in results if r['status']=='succeeded'],key=score)
  if not good: break
  parents=[r['genome'] for r in good[:max(2,min(4,len(good)))]]
  nxt=[parents[0]]; seen_next={key(parents[0])}
  while len(nxt)<population:
   child=mutate(crossover(rng.choice(parents),rng.choice(parents),rng),rng)
   if key(child) not in seen_next: seen_next.add(key(child)); nxt.append(child)
  pop=nxt
 best=min([r for r in history if r['status']=='succeeded'],key=score,default=None)
 return {'schema':1,'repo_id':gitw._id(gitw._repo(repo_ref)),'population':population,'generations':generations,'evaluated':len(history),'best':best,'history':history}

def connect():
 c=sqlite3.connect(runtime().state/'compiler-autotune.sqlite3',timeout=30); c.execute('''CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,repo_id TEXT,created_ns INTEGER,generation INTEGER,genome TEXT,status TEXT,metrics TEXT,error TEXT)'''); c.commit(); return c

def eval_genome(repo_ref:str,g:dict,generation:int=0,repeats:int=5)->dict:
 repo=gitw._repo(repo_ref); rid=gitw._id(repo); m=prog.manifest(repo); label='cc-'+uuid.uuid4().hex[:8]
 wt_rec=gitw.worktree_create(repo_ref,label); wt=Path(wt_rec['worktree']); env=prog.safe_env({'CFLAGS':flags(g)})
 rec={'id':str(uuid.uuid4()),'repo_id':rid,'generation':generation,'genome':g,'cflags':env['CFLAGS']}; box=None
 try:
  box=sand.start(wt)
  build=prog.run_many(box,m['build'],env,int(m.get('build_timeout',600)))
  rec['build']=build
  if not build or build[-1]['code']!=0: rec.update({'status':'build_failed','error':'compile gate failed'}); return rec
  tests=prog.run_many(box,m['tests'],env,int(m.get('test_timeout',300)))
  rec['tests']=tests
  if not tests or tests[-1]['code']!=0: rec.update({'status':'test_failed','error':'test gate failed'}); return rec
  bench=[]
  prefix=[] # CPU affinity is bound by the sandbox capability, not a host-specific CPU 0.
  for cmd in m.get('warmup',[]):
   r=prog.timed(box,prefix+cmd,env,int(m.get('benchmark_timeout',300)))
   if r['code']!=0: raise RuntimeError('warmup failed')
  for _ in range(max(1,min(repeats,20))):
   for cmd in m['benchmarks']:
    r=prog.timed(box,prefix+cmd,env,int(m.get('benchmark_timeout',300)))
    if r['code']!=0: raise RuntimeError('benchmark failed')
    bench.append(r)
  import statistics
  rec['metrics']={'wall_seconds_median':statistics.median(x['seconds'] for x in bench),
                  'max_rss_kib_median':statistics.median(x['max_rss_kib'] for x in bench),**prog.artifact_metrics(wt,m)}
  rec['benchmarks']=bench
  rec['status']='succeeded'; return rec
 except Exception as e:
  rec.update({'status':'failed','error':f'{type(e).__name__}: {e}'}); return rec
 finally:
  if box: sand.stop(box)
  gitw.release(wt_rec)

def save(rec:dict):
 c=connect(); c.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?,?,?,?)',
   (rec['id'],rec['repo_id'],time.time_ns(),rec['generation'],json.dumps(rec['genome'],sort_keys=True),rec['status'],json.dumps(rec.get('metrics'),sort_keys=True) if rec.get('metrics') else None,rec.get('error'))); c.commit(); c.close()
