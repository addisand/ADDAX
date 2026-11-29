# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Owned Python CPU-process entrypoint with bounded JSON/stdio provider ports."""
from __future__ import annotations
from pathlib import Path
import json
import os
import signal
import sys
import uuid
import time
from .ports import Runtime, bind, digest
from .context_coverage import ContextCoverageError, budget, required_paths, read_source
from .optimizer_sandbox import RootlessSandbox
from . import evo_goal, evo_optimizer, program_llm_mutator, program_optimizer, program_compare, compiler_autotune, evo_triad


def read_json():
    line = sys.stdin.buffer.readline(4_000_001)
    if not line or len(line) > 4_000_000 or not line.endswith(b'\n'):
        raise ValueError('bounded JSON input line required')
    return json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))


def emit(value):
    data = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    if len(data.encode()) > 4_000_000:
        raise ValueError('output envelope too large')
    print(data, flush=True)


class StdioProvider:
    def complete(self, role, prompt):
        rid = uuid.uuid4().hex
        emit({'type': 'provider_request', 'requestId': rid, 'role': role,
              'input': {'messages': [{'role': 'user', 'content': prompt}]}})
        result = read_json()
        if set(result) != {'type', 'requestId', 'result'} or result['type'] != 'provider_result' or result['requestId'] != rid:
            raise ValueError('provider response identity mismatch')
        return result['result']


class Cancelled(BaseException):
    pass


class CleanupUncertain(RuntimeError):
    pass


def run(config, operation, args):
    from .admission import verify
    if not verify()['ready']:
        raise RuntimeError('engine provenance/port admission unavailable')
    required = {'state', 'repo', 'worktrees', 'base_commit', 'evaluator', 'allowed_paths', 'oracle', 'image_id', 'cpus', 'owner', 'roles'}
    optional = {'context_budget_chars', 'context_required_sources', 'context_seeds'}
    if not required.issubset(config) or set(config) - required - optional:
        raise ValueError('strict host runtime configuration required')
    if set(config) & optional and not optional.issubset(config):
        raise ValueError('complete native context policy required')
    sandbox = RootlessSandbox(config['image_id'], Path(config['oracle']), config['cpus'], config['owner'], config['evaluator']['oracle_sha256'])
    rt = Runtime(Path(config['state']), Path(config['repo']), Path(config['worktrees']), config['base_commit'], config['evaluator'],
                 tuple(config['allowed_paths']), sandbox, StdioProvider(), config['roles'],
                 context_budget_chars=budget(config.get('context_budget_chars', args.get('budget_chars', 800000) if operation == 'generate' else 800000)),
                 context_required_sources=required_paths(config.get('context_required_sources', [])),
                 context_seeds=required_paths(config.get('context_seeds', args.get('seeds', []) if operation == 'generate' else [])))
    repo_ref = str(rt.repo)
    started_ns = time.time_ns()
    try:
        with bind(rt):
            if operation == 'doctor':
                return {'engine': verify(), 'sandbox': sandbox.doctor()}
            if operation == 'baseline':
                result = evo_optimizer.create_baseline(repo_ref)
            elif operation == 'generate':
                if required_paths(args['seeds']) != rt.context_seeds:
                    raise ValueError('generation seeds differ from host policy')
                if args.get('budget_chars', rt.context_budget_chars) != rt.context_budget_chars:
                    raise ValueError('generation budget differs from host policy')
                result = program_llm_mutator.generate(repo_ref, args['goal'], args['seeds'], rt.context_budget_chars, args.get('parents'))
            elif operation == 'crossover':
                result = evo_triad.crossover(repo_ref, args['source'], args['parents'], args['goal'])
            elif operation == 'evaluate':
                result = program_optimizer.evaluate(repo_ref, args['candidate'], args.get('repeats', 3))
            elif operation == 'compare':
                result = program_compare.compare(repo_ref, args['baseline'], args['candidate'], args.get('repeats', 31))
            elif operation == 'compiler':
                result = compiler_autotune.evolve(repo_ref, args.get('population', 8), args.get('generations', 3), args.get('repeats', 5), args.get('seed', 68))
            elif operation == 'critic':
                source = args['source']
                rt.validate_edit(source)
                goal = evo_goal.compile_goal(args['goal'])
                after = evo_triad.candidate_source(repo_ref, source, args['candidate'])
                result = evo_goal.critic(goal, read_source(rt.repo, source), after)
            elif operation == 'history':
                result = {'history': evo_optimizer.history(repo_ref), 'pareto': evo_optimizer.pareto(repo_ref)}
            else:
                raise ValueError('unsupported engine operation')
            return {'result': result, 'providerEvidence': rt.provider_history, 'engine_id': 'addax-composite-20260916',
                    'source_commit': rt.base_commit, 'evaluator_sha256': rt.evaluator_hash, 'optimization_success': False,
                    'promotion': 'lead-review-required'}
    finally:
        cleanup_error = False
        try:
            sandbox.close()
            with bind(rt):
                for rec in list(rt.owned_worktrees.values()):
                    from .git_workbench import release
                    release(rec)
        except BaseException:
            cleanup_error = True
        if operation != 'doctor':
            record = {'operation': operation, 'input_sha256': digest(args), 'source_commit': rt.base_commit,
                      'pid': os.getpid(), 'started_ns': str(started_ns), 'finished_ns': str(time.time_ns()),
                      'evaluator_sha256': rt.evaluator_hash, 'provider_evidence': rt.provider_history,
                      'status': 'draining' if cleanup_error else 'interrupted' if sys.exc_info()[0] else 'completed',
                      'result': locals().get('result'), 'exception': sys.exc_info()[0].__name__ if sys.exc_info()[0] else None,
                      'context_coverage': rt.context_reports,
                      'context_rejection': sys.exc_info()[1].diagnostic if isinstance(sys.exc_info()[1], ContextCoverageError) else None}
            try:
                with (rt.state/'attempts'/(config['owner']+'.json')).open('x') as f:
                    json.dump(record, f, sort_keys=True, allow_nan=False)
            except BaseException:
                if cleanup_error:
                    raise CleanupUncertain('cleanup and attempt persistence uncertain') from None
                raise
        if cleanup_error:
            raise CleanupUncertain('owned work cleanup could not be confirmed') from None


def main():
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: (_ for _ in ()).throw(Cancelled()))
    request = read_json()
    if set(request) != {'config', 'operation', 'args'}:
        raise ValueError('strict operation envelope required')
    try:
        result = run(request['config'], request['operation'], request['args'])
        emit({'type': 'result', 'status': 'completed', 'result': result, 'draining': False})
    except Cancelled:
        emit({'type': 'result', 'status': 'cancelled', 'draining': False})
    except BaseException as exc:
        # Paths, source text and provider error bodies stay in private artifacts.
        emit({'type': 'result', 'status': 'failed', 'error': type(exc).__name__, 'draining': isinstance(exc, CleanupUncertain)})
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
