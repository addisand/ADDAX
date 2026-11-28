# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import json, subprocess, tempfile
from pathlib import Path
from . import evo_optimizer as evo, git_workbench as gitw, evo_llm_mutator as mut, evo_goal as goals
from .ports import runtime

def candidate_patch(cid):
    return evo.candidate_patch(gitw._id(runtime().repo), cid)


def candidate_source(repo_ref, rel, cid):
    repo = gitw._repo(repo_ref)
    runtime().validate_edit(rel)
    wt = gitw.worktree_create(repo_ref, 'inspect-' + cid[:8])
    try:
        evo.apply_patch(Path(wt['worktree']), candidate_patch(cid))
        return (Path(wt['worktree']) / rel).read_text(encoding='utf-8')
    finally:
        gitw.release(wt)


def merge_metrics(cid, extra):
    c = evo.db()
    try:
        row = c.execute('select metrics from candidates where id=? and repo_id=?', (cid, gitw._id(runtime().repo))).fetchone()
        if not row:
            raise ValueError('candidate not found')
        base = json.loads(row[0]) if row[0] else {}
        base.update(extra)
        c.execute('update candidates set metrics=? where id=?', (json.dumps(base, sort_keys=True), cid))
        c.commit()
        return base
    finally:
        c.close()

def evaluate_goal(repo_ref:str,rel:str,cid:str,goal_text:str,critic_model=None)->dict:
    repo=gitw._repo(repo_ref); before=(repo/rel).read_text(encoding='utf-8'); after=candidate_source(repo_ref,rel,cid)
    goal=goals.compile_goal(goal_text)
    det=goals.deterministic_score(goal,goals.source_metrics(after))
    crit=goals.critic(goal,before,after,critic_model)
    extra={'abstract_goal_sha256':goal['goal_sha256'],'deterministic_goal_score':det['total'],
           'critic_goal_score':crit['score'],'critic_verdict':crit.get('verdict','')}
    merge_metrics(cid,extra)
    return {'candidate_id':cid,'goal':goal,'deterministic':det,'critic':crit,'combined_score':round(0.65*det['total']+0.35*crit['score'],3)}

def generate(repo_ref:str,rel:str,goal_text:str,count:int=3)->list[dict]:
    count=max(1,min(int(count),8)); out=[]
    prompts=[f"Improve this code for the abstract objective: {goal_text}. Make a conservative semantics-preserving mutation.",
             f"Find a different implementation strategy that improves: {goal_text}. Preserve interfaces and behavior.",
             f"Act as a hostile reviewer then rewrite only what is needed to improve: {goal_text}. Do not game tests or benchmarks."]
    for i in range(count): out.append(mut.generate(repo_ref,rel,prompts[i%len(prompts)],[]))
    return out

def crossover(repo_ref:str,rel:str,parent_ids:list[str],goal_text:str)->dict:
    if len(parent_ids)<2: raise ValueError('crossover requires >=2 parents')
    variants=[candidate_source(repo_ref,rel,c) for c in parent_ids[:4]]
    instruction=("Combine the strongest ideas from these parent candidates into one new implementation for the goal: "+goal_text+
                 ". Preserve observable behavior and public interfaces. Do not concatenate blindly. PARENT VARIANTS:\n\n"+
                 '\n\n--- PARENT ---\n'.join(variants))
    # use temporary source mutation prompt through the normal generator, but ancestry records genetic parents
    runtime().validate_edit(rel)
    repo=gitw._repo(repo_ref); src=(repo/rel).read_text(encoding='utf-8')
    prompt=("You are performing genetic crossover in an empirical software optimiser. "+instruction+
            "\nReturn only the complete replacement source file. ORIGINAL BASE:\n"+src)
    replacement=mut.ask(prompt)
    wt=gitw.worktree_create(repo_ref,'cross'); p=Path(wt['worktree'])
    try:
        (p/rel).write_text(replacement,encoding='utf-8')
        patch=gitw.command(['git','-C',str(p),'diff','--binary','--',rel],capture_output=True,text=True,check=True).stdout
        if not patch.strip(): raise RuntimeError('crossover produced no diff')
        with tempfile.NamedTemporaryFile('w',suffix='.patch',delete=False,dir=runtime().state/'generated') as f: f.write(patch); tmp=f.name
        return evo.create_candidate(repo_ref,tmp,parent_ids)
    finally:
        gitw.release(wt)
