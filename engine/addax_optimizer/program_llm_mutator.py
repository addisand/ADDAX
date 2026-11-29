# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import hashlib, json, re, subprocess, uuid
from pathlib import Path
from . import evo_optimizer as evo, git_workbench as gitw, repo_context as rc
from .ports import runtime
from . import context_coverage as coverage

PROTECTED_PREFIXES=('.git/','.github/','.officelinux/','tests/','test/')

def safe_path(rel:str)->bool:
 p=Path(rel)
 return bool(rel) and not p.is_absolute() and '..' not in p.parts and not any(rel.startswith(x) for x in PROTECTED_PREFIXES) and not p.name.startswith('test')

def parse_edits(text:str)->list[dict]:
 t=text.strip()
 if t.startswith('```'):
  t=re.sub(r'^```(?:json)?\s*','',t,flags=re.I); t=re.sub(r'\s*```$','',t)
 try: obj=json.loads(t)
 except Exception:
  a=t.find('{'); b=t.rfind('}')
  if a<0 or b<=a: raise RuntimeError('coder returned no JSON edit object')
  obj=json.loads(t[a:b+1])
 edits=obj.get('edits') if isinstance(obj,dict) else None
 if not isinstance(edits,list) or not 1<=len(edits)<=16: raise ValueError('edits list must contain 1..16 operations')
 out=[]
 for e in edits:
  if not isinstance(e,dict): raise ValueError('invalid edit')
  rel=e.get('path'); old=e.get('old'); new=e.get('new')
  if not isinstance(rel,str) or not safe_path(rel): raise ValueError('unsafe edit path')
  if not isinstance(old,str) or not old or len(old)>120000: raise ValueError('invalid old block')
  if not isinstance(new,str) or len(new)>240000: raise ValueError('invalid new block')
  out.append({'path':rel,'old':old,'new':new})
 return out

def apply_edits(wt:Path,edits:list[dict])->list[str]:
 changed=[]
 for e in edits:
  runtime().validate_edit(e['path'])
  p=(wt/e['path']).resolve()
  if not p.is_relative_to(wt) or not p.is_file(): raise ValueError('edit target unavailable: '+e['path'])
  s=p.read_text(encoding='utf-8'); n=s.count(e['old'])
  if n!=1: raise RuntimeError(f"old block must match exactly once in {e['path']} (matches={n})")
  p.write_text(s.replace(e['old'],e['new'],1),encoding='utf-8'); changed.append(e['path'])
 return sorted(set(changed))

def generate(repo_ref:str,goal:str,seeds:list[str],budget_chars:int=800000,parents=None)->dict:
 repo=gitw._repo(repo_ref); rid=gitw._id(repo)
 coverage.budget(budget_chars)
 if runtime().context_required_sources and (budget_chars != runtime().context_budget_chars or coverage.required_paths(seeds) != runtime().context_seeds):
  raise coverage.ContextCoverageError('context_host_policy_mismatch')
 if not isinstance(goal,str) or not 1<=len(goal)<=1000: raise ValueError('goal length')
 parent_ids=list(parents or [])[:4]
 parent_text=[]
 for pid in parent_ids:
  pp=(runtime().state/'candidates')/rid/str(pid)/'candidate.patch'
  if pp.is_file(): parent_text.append(f'PARENT {pid}:\n'+pp.read_text()[:120000])
 parents_blob='\n'.join(parent_text)
 wt_rec=gitw.worktree_create(repo_ref,'progcheck-'+uuid.uuid4().hex[:8]); wt=Path(wt_rec['worktree'])
 try:
  # A mutation starts from the first selected parent's actual genome. Additional parents are context only.
  if parent_ids:
   base_parent=(runtime().state/'candidates')/rid/str(parent_ids[0])/'candidate.patch'
   if not base_parent.is_file(): raise ValueError('primary parent patch unavailable')
   evo.apply_patch(wt,base_parent)
  effective_required=runtime().context_required_sources or tuple(seeds)
  captured=coverage.packed(wt,seeds,budget_chars,effective_required,rid)
  pack=captured.pack
  prompt=("You are generating ONE whole-program optimisation descendant. Return strict JSON only as "
         "{\"edits\":[{\"path\":\"relative/file\",\"old\":\"exact existing block\",\"new\":\"replacement block\"}]}. "
         "Use small exact replacements, possibly across multiple production/build files. Never edit tests, benchmarks, .officelinux, validation/oracle code. "
         "Preserve externally observable behaviour. Do not add network access, shell execution, test bypasses or benchmark bypasses. "
         "The workspace already contains the primary parent genome when one is supplied. The candidate will be compiled from clean state, tested and benchmarked empirically.\n"
         f"GOAL: {goal}\nDEPENDENCY GRAPH:\n{json.dumps(pack['dependency_graph'],sort_keys=True)}\n"
         f"PARENT GENOMES (primary parent is materialized; other parents are inspiration only):\n{parents_blob}\n"
         f"WORKSPACE (~{pack['estimated_tokens']} estimated tokens):\n{pack['context']}")
  runtime().context_reports.append(coverage.verify_prompt(captured,prompt))
  raw=ask(prompt)
  try: edits=parse_edits(raw)
  except Exception:
   bad=(runtime().state/'generated'); bad.mkdir(parents=True,exist_ok=True)
   (bad/f'invalid-program-{uuid.uuid4()}.txt').write_text(raw)
   suffix='\nSTRICT RETRY: JSON only. Every old block must be copied exactly from WORKSPACE.'
   retry_prompt=prompt+suffix
   runtime().context_reports.append(coverage.verify_prompt(captured,retry_prompt,suffix))
   edits=parse_edits(ask(retry_prompt))
  changed=apply_edits(wt,edits)
  # Diff against the original repository base, so the stored child genome includes inherited parent changes.
  cp=gitw.command(['git','-C',str(wt),'diff','HEAD','--binary'],text=True,capture_output=True,timeout=60)
  patch=cp.stdout
  if not patch.strip(): raise RuntimeError('structured edits produced no diff')
  if len(patch.encode())>2_000_000: raise RuntimeError('generated patch exceeds 2MB')
  tmp=(runtime().state/'generated'); tmp.mkdir(parents=True,exist_ok=True)
  pp=tmp/f'program-{uuid.uuid4()}.patch'; pp.write_text(patch)
 finally:
  gitw.release(wt_rec)
 rec=evo.create_candidate(repo_ref,str(pp),parent_ids)
 rec.update({'model':runtime().model('coder'),'goal_sha256':hashlib.sha256(goal.encode()).hexdigest(),'changed_files':changed,
             'context_files':pack['selected_files'],'context_estimated_tokens':pack['estimated_tokens'],'generated_patch':str(pp),'protocol':'structured-edits-v2-parent-materialized'})
 return rec

def ask(prompt: str) -> str:
 return runtime().complete('coder', prompt)
