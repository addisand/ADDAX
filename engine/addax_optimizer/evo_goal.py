# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
from __future__ import annotations
import ast, hashlib, json, re, math
from .ports import runtime

GOAL_LIBRARY={
 'security':{'signals':['dangerous_calls','shell_true','broad_except'],'weights':{'dangerous_calls':-4,'shell_true':-4,'broad_except':-1}},
 'robustness':{'signals':['bare_except','broad_except','raise_count','validation_checks'],'weights':{'bare_except':-3,'broad_except':-1,'raise_count':0.2,'validation_checks':0.3}},
 'maintainability':{'signals':['max_function_lines','function_count','docstrings','type_hints'],'weights':{'max_function_lines':-0.05,'docstrings':0.3,'type_hints':0.2}},
 'readability':{'signals':['max_function_lines','docstrings','comment_lines'],'weights':{'max_function_lines':-0.05,'docstrings':0.2,'comment_lines':0.05}},
 'testability':{'signals':['function_count','global_writes','dangerous_calls'],'weights':{'function_count':0.05,'global_writes':-0.5,'dangerous_calls':-1}},
 'observability':{'signals':['logging_calls','raise_count'],'weights':{'logging_calls':0.4,'raise_count':0.1}},
 'portability':{'signals':['platform_specific','shell_true','dangerous_calls'],'weights':{'platform_specific':-1,'shell_true':-2,'dangerous_calls':-1}},
 'concurrency':{'signals':['global_writes','sleep_calls','locks'],'weights':{'global_writes':-0.5,'sleep_calls':-0.2,'locks':0.5}},
}

ALIASES={'secure':'security','safer':'security','robust':'robustness','reliable':'robustness','maintainable':'maintainability','clean':'readability','readable':'readability','observable':'observability','portable':'portability','concurrent':'concurrency','thread safe':'concurrency'}

MEASURED_ALIASES={
 'faster':[{'metric':'wall_seconds_median','goal':'min'},{'metric':'throughput','goal':'max'}],
 'speed':[{'metric':'wall_seconds_median','goal':'min'},{'metric':'throughput','goal':'max'}],
 'latency':[{'metric':'wall_seconds_median','goal':'min'}],
 'throughput':[{'metric':'throughput','goal':'max'}],
 'less memory':[{'metric':'max_rss_kib_median','goal':'min'}],
 'memory':[{'metric':'max_rss_kib_median','goal':'min'}],
 'ram':[{'metric':'max_rss_kib_median','goal':'min'}],
 'rss':[{'metric':'max_rss_kib_median','goal':'min'}],
 'smaller binary':[{'metric':'artifact_bytes_total','goal':'min'}],
 'smaller':[{'metric':'artifact_bytes_total','goal':'min'}],
 'build faster':[{'metric':'build_seconds_total','goal':'min'}],
 'compile faster':[{'metric':'build_seconds_total','goal':'min'}],
}

def compile_goal(text:str)->dict:
    raw=' '.join(text.split()).strip()
    if not 1<=len(raw)<=500: raise ValueError('goal must be 1..500 chars')
    lower=raw.lower(); dims=[]
    for key in GOAL_LIBRARY:
        if key in lower: dims.append(key)
    for token,key in ALIASES.items():
        if token in lower and key not in dims: dims.append(key)
    measured=[]
    for token,objs in MEASURED_ALIASES.items():
        if token in lower:
            for obj in objs:
                if obj not in measured: measured.append(obj)
    if not dims and not measured: dims=['maintainability','robustness']
    return {'schema':2,'goal':raw,'goal_sha256':hashlib.sha256(raw.encode()).hexdigest(),
            'dimensions':dims,'library':{k:GOAL_LIBRARY[k] for k in dims},'measured_objectives':measured}

def source_metrics(text:str)->dict:
    try: tree=ast.parse(text)
    except SyntaxError as e: return {'syntax_ok':False,'syntax_error':str(e)}
    metrics={'syntax_ok':True,'function_count':0,'max_function_lines':0,'docstrings':0,'type_hints':0,
             'comment_lines':sum(1 for x in text.splitlines() if x.lstrip().startswith('#')),
             'bare_except':0,'broad_except':0,'raise_count':0,'validation_checks':0,'dangerous_calls':0,
             'shell_true':0,'logging_calls':0,'global_writes':0,'platform_specific':0,'sleep_calls':0,'locks':0}
    dangerous={'eval','exec','compile','pickle.loads','marshal.loads','os.system','subprocess.Popen'}
    platform=('winreg','ctypes.windll','/proc/','/sys/','os.uname')
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            metrics['function_count']+=1
            end=getattr(node,'end_lineno',node.lineno); metrics['max_function_lines']=max(metrics['max_function_lines'],end-node.lineno+1)
            if ast.get_docstring(node): metrics['docstrings']+=1
            metrics['type_hints']+=sum(1 for a in node.args.args if a.annotation is not None)+int(node.returns is not None)
        elif isinstance(node,ast.ExceptHandler):
            if node.type is None: metrics['bare_except']+=1
            elif isinstance(node.type,ast.Name) and node.type.id in {'Exception','BaseException'}: metrics['broad_except']+=1
        elif isinstance(node,ast.Raise): metrics['raise_count']+=1
        elif isinstance(node,ast.Assert): metrics['validation_checks']+=1
        elif isinstance(node,ast.Global): metrics['global_writes']+=len(node.names)
        elif isinstance(node,ast.Call):
            name=call_name(node.func)
            if name in dangerous: metrics['dangerous_calls']+=1
            if name.startswith('logging.') or name.startswith('logger.'): metrics['logging_calls']+=1
            if name in {'time.sleep','asyncio.sleep'}: metrics['sleep_calls']+=1
            if name.endswith('Lock') or name.endswith('RLock'): metrics['locks']+=1
            for kw in node.keywords:
                if kw.arg=='shell' and isinstance(kw.value,ast.Constant) and kw.value.value is True: metrics['shell_true']+=1
    metrics['platform_specific']=sum(text.count(x) for x in platform)
    return metrics

def call_name(node):
    if isinstance(node,ast.Name): return node.id
    if isinstance(node,ast.Attribute): return call_name(node.value)+'.'+node.attr
    return ''

def deterministic_score(goal:dict,metrics:dict)->dict:
    scores={}
    if not metrics.get('syntax_ok'): return {'total':-999,'dimensions':{},'metrics':metrics}
    for dim in goal['dimensions']:
        cfg=GOAL_LIBRARY[dim]; s=5.0
        for key,w in cfg['weights'].items(): s+=float(metrics.get(key,0))*float(w)
        scores[dim]=round(max(0.0,min(10.0,s)),3)
    total=round(sum(scores.values())/len(scores),3) if scores else 0.0
    return {'total':total,'dimensions':scores,'metrics':metrics}


def critic(goal: dict, before: str, after: str, model=None):
    if model is not None and model != runtime().model('critic'):
        raise ValueError('critic model must match the host-bound role')
    # Original critic prompt/score policy; only the provider transport is injected.
    prompt=("You are the adversarial critic in a software-evolution system. Judge the candidate only against the stated goal. "
            "Do not assume tests prove qualities they do not measure. Look for regressions, hidden failure modes, security issues and maintainability costs. "
            "Return strict JSON with keys score (0..10), strengths (array), risks (array), verdict (reject|weak|promising|strong).\n"
            f"GOAL: {goal['goal']}\nBEFORE:\n{before[:30000]}\nAFTER:\n{after[:30000]}")
    text = runtime().complete('critic', prompt)
    match = re.search(r'\{.*\}', text, re.S)
    if not match:
        raise RuntimeError('critic returned no JSON')
    out = json.loads(match.group(0))
    out['model'] = runtime().model('critic')
    score = float(out.get('score', 0))
    if not math.isfinite(score):
        raise ValueError('nonfinite critic score')
    out['score'] = max(0.0, min(10.0, score))
    return out
