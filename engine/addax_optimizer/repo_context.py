# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import json, re
from pathlib import Path
from . import git_workbench as gitw

CODE_EXT={'.py','.c','.h','.cc','.cpp','.hpp','.rs','.go','.js','.ts','.tsx','.java'}

SPECIAL={'Makefile','CMakeLists.txt','pyproject.toml','Cargo.toml','go.mod','package.json','meson.build'}

SKIP={'.git','.venv','venv','node_modules','build','dist','models','__pycache__'}
PRIVATE_DIRS={'.ssh','.gnupg','.aws','.azure','.secrets','.codex','.claude'}
PRIVATE_NAMES={'auth.json','credentials.json','routing.json','terminal.env'}

def files(repo:Path):
 out=[]
 for p in repo.rglob('*'):
  if any(x in SKIP for x in p.relative_to(repo).parts): continue
  if any(x in PRIVATE_DIRS for x in p.relative_to(repo).parts) or p.name in PRIVATE_NAMES or p.name == '.env' or p.name.startswith('.env.'): continue
  if p.is_symlink(): raise ValueError('symlinked context path refused')
  if not p.is_file(): continue
  if p.suffix.lower() in CODE_EXT or p.name in SPECIAL or '.officelinux' in p.parts:
   out.append(p)
 return sorted(out)

def local_deps(repo:Path,p:Path,known:set[str])->list[str]:
 rel=p.relative_to(repo).as_posix(); text=p.read_text(errors='ignore'); deps=set()
 if p.suffix.lower() in {'.c','.h','.cc','.cpp','.hpp'}:
  for x in re.findall(r'^\s*#\s*include\s*"([^"]+)"',text,re.M):
   q=(p.parent/x).resolve()
   if q.is_relative_to(repo) and q.relative_to(repo).as_posix() in known: deps.add(q.relative_to(repo).as_posix())
 elif p.suffix.lower()=='.py':
  for mod in re.findall(r'^\s*(?:from|import)\s+([A-Za-z_][\w.]*)',text,re.M):
   q=repo/Path(*mod.split('.'))
   for c in (q.with_suffix('.py'),q/'__init__.py'):
    if c.is_file() and c.relative_to(repo).as_posix() in known: deps.add(c.relative_to(repo).as_posix())
 elif p.suffix.lower() in {'.js','.ts','.tsx'}:
  for x in re.findall(r'(?:from\s+|require\()["\'](\.[^"\']+)',text):
   base=(p.parent/x)
   for c in [base,*[base.with_suffix(e) for e in ('.js','.ts','.tsx')]]:
    if c.is_file() and c.relative_to(repo).as_posix() in known: deps.add(c.relative_to(repo).as_posix())
 return sorted(deps)

def graph_path(repo:Path,repo_id:str|None=None)->dict:
 repo=repo.resolve(); fs=files(repo); known={p.relative_to(repo).as_posix() for p in fs}
 nodes={rel:{'bytes':(repo/rel).stat().st_size,'deps':local_deps(repo,repo/rel,known)} for rel in sorted(known)}
 return {'schema':1,'repo_id':repo_id or gitw._id(repo),'root':str(repo),'files':len(nodes),'bytes':sum(x['bytes'] for x in nodes.values()),'nodes':nodes}

def graph(repo_ref:str)->dict:
 repo=gitw._repo(repo_ref); return graph_path(repo,gitw._id(repo))

def closure(nodes:dict,seeds:list[str])->list[str]:
 seen=set(); stack=list(seeds)
 while stack:
  x=stack.pop()
  if x in seen or x not in nodes: continue
  seen.add(x); stack.extend(nodes[x]['deps'])
 return sorted(seen)

def pack_path(repo:Path,seeds:list[str]|None=None,budget_chars:int=800000,repo_id:str|None=None)->dict:
 repo=repo.resolve(); g=graph_path(repo,repo_id); nodes=g['nodes']; seeds=[x for x in (seeds or []) if x in nodes]
 preferred=[]
 for x in nodes:
  low=x.lower()
  if x in seeds or x.split('/')[-1] in SPECIAL or '/test' in low or low.startswith('test') or '.officelinux/' in x: preferred.append(x)
 selected=closure(nodes,seeds)
 for x in preferred:
  if x not in selected: selected.append(x)
 for x in sorted(nodes,key=lambda k:(0 if k in selected else 1,nodes[k]['bytes'])):
  if x not in selected: selected.append(x)
 parts=[]; used=0; kept=[]
 for rel in selected:
  text=(repo/rel).read_text(errors='ignore'); block=f'\n===== FILE {rel} =====\n{text}\n'
  if used+len(block)>budget_chars: continue
  parts.append(block); kept.append(rel); used+=len(block)
 return {'schema':1,'repo_id':g['repo_id'],'repo_bytes':g['bytes'],'selected_files':kept,'selected_bytes':used,
         'estimated_tokens':round(used/3.6),'budget_chars':budget_chars,'dependency_graph':{k:nodes[k]['deps'] for k in kept},'context':' '.join(parts)}

def pack(repo_ref:str,seeds:list[str]|None=None,budget_chars:int=800000)->dict:
 repo=gitw._repo(repo_ref); return pack_path(repo,seeds,budget_chars,gitw._id(repo))
