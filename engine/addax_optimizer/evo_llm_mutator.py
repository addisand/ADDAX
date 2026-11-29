# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import hashlib, json, subprocess, uuid
from pathlib import Path
from . import evo_optimizer as evo, git_workbench as gitw
from .ports import runtime
from . import context_coverage as coverage

def clean_code(text:str)->str:
    t=text.strip()
    if t.startswith('```'):
        lines=t.splitlines()[1:]
        if lines and lines[-1].strip()=='```': lines=lines[:-1]
        t='\n'.join(lines).strip()
    if not t: raise RuntimeError('coder returned empty mutation')
    return t+'\n'

def generate(repo_ref:str,rel:str,instruction:str,parents=None)->dict:
    runtime().validate_edit(rel)
    repo=gitw._repo(repo_ref); src=(repo/rel).resolve()
    if not src.is_relative_to(repo) or not src.is_file(): raise ValueError('mutable file must be inside registered repo')
    if src.stat().st_size>200_000: raise ValueError('mutable file exceeds 200KB')
    if not isinstance(instruction,str) or not 1<=len(instruction)<=1000 or any(ord(c)<32 for c in instruction): raise ValueError('invalid mutation instruction')
    wt_rec=gitw.worktree_create(repo_ref,'llm-'+uuid.uuid4().hex[:8]); wt=Path(wt_rec['worktree'])
    try:
        target=(wt/rel).resolve()
        if not target.is_relative_to(wt) or not target.is_file(): raise ValueError('worktree target unavailable')
        original=target.read_text(encoding='utf-8')
        captured=coverage.direct(wt,rel,runtime().context_required_sources,runtime().context_budget_chars,'direct_context_incomplete')
        prompt=("You are generating ONE candidate for an empirical software optimiser. Preserve observable behaviour and public interfaces. "
                "Do not disable tests, benchmarks, validation, logging or error handling. Do not add network/file/process access unless already required. "
                f"Optimization objective: {instruction}\nReturn only the complete replacement source file, no Markdown.\n\nSOURCE:\n{original}")
        captured.check()
        runtime().context_reports.append(coverage.direct_aggregate([captured],[original],runtime().context_budget_chars))
        target.write_text(ask(prompt),encoding='utf-8')
        cp=gitw.command(['git','-C',str(wt),'diff','--binary','--',rel],text=True,capture_output=True,timeout=60)
        patch=cp.stdout
        if not patch.strip(): raise RuntimeError('coder produced no source diff')
        if len(patch.encode())>2_000_000: raise RuntimeError('generated patch exceeds bound')
        tmp=runtime().state/'generated'; tmp.mkdir(parents=True,exist_ok=True)
        pp=tmp/f'{uuid.uuid4()}.patch'; pp.write_text(patch)
        rec=evo.create_candidate(repo_ref,str(pp),parents or [])
        rec.update({'model':runtime().model('coder'),'source_path':rel,'instruction_sha256':hashlib.sha256(instruction.encode()).hexdigest(),'generated_patch':str(pp)})
        return rec
    finally:
        gitw.release(wt_rec)

def ask(prompt: str) -> str:
 return clean_code(runtime().complete('coder', prompt))
