#!/usr/bin/env python3
"""Explicit physical isolation probe. Requires existing image; never pulls one."""
from pathlib import Path
import argparse
import json
import os
import shutil
import subprocess
import sys
import uuid
sys.dont_write_bytecode = True
sys.pycache_prefix = '/dev/null'
sys.path.append(str(Path(__file__).resolve().parents[1]))
from addax_optimizer.ports import Runtime, bind, digest
from addax_optimizer import git_workbench as gitw, evo_optimizer as archive, program_optimizer as evaluator
from addax_optimizer.optimizer_sandbox import RootlessSandbox
from addax_optimizer.admission import verify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--cpus', required=True)
    a = parser.parse_args()
    if not verify()['ready']:
        raise RuntimeError('engine admission unavailable')
    root = Path(a.root)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    fixture = Path(__file__).resolve().parents[1]/'fixtures/c-project'
    shutil.copytree(fixture/'project', root/'project')
    shutil.copytree(fixture/'oracle', root/'oracle')
    repo = root/'project'
    def git(*args):
        return gitw.command(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Synthetic fixture')
    git('config', 'user.email', 'fixture@example.invalid')
    git('config', 'commit.gpgsign', 'false')
    git('add', '.')
    git('commit', '-qm', 'frozen synthetic baseline')
    oracle_hash = digest({p.relative_to(root/'oracle').as_posix(): digest(p.read_bytes()) for p in sorted((root/'oracle').rglob('*')) if p.is_file()})
    sandbox = RootlessSandbox(a.image, root/'oracle', list(map(int, a.cpus.split(','))), 'probe-'+uuid.uuid4().hex, oracle_hash)
    m = {'schema': 2, 'oracle_sha256': oracle_hash, 'build': [['/usr/bin/python3', '-I', '-S', '/oracle/build.py']],
         'tests': [['/workspace/addax-test']], 'warmup': [['/workspace/addax-bench']], 'benchmarks': [['/workspace/addax-bench']],
         'artifacts': ['addax-bench'], 'objectives': [{'metric': 'wall_seconds_median', 'goal': 'min'}],
         'build_timeout': 30, 'test_timeout': 30, 'benchmark_timeout': 30}
    rt = Runtime(root/'state', repo, root/'worktrees', git('rev-parse', 'HEAD'), m, ('sum.c',), sandbox)
    result = {'admission': verify(), 'sandbox': sandbox.doctor()}
    with bind(rt):
        wt = gitw.worktree_create(str(repo), 'containment')
        box = None
        try:
            box = sandbox.start(Path(wt['worktree']))
            script = "import os,json;print(json.dumps({'uid':os.getuid(),'home':os.environ.get('HOME'),'host_secret':os.environ.get('ADDAX_FORBIDDEN_SECRET'),'caps':{x.split(':')[0]:x.split(':')[1].strip() for x in open('/proc/self/status') if x.startswith(('CapEff:','CapPrm:','CapBnd:','CapAmb:','CapInh:'))}}))"
            probe = sandbox.run(box, ['/usr/bin/python3', '-I', '-S', '-c', script], timeout=10)
            inside = json.loads(probe['stdout'])
            assert inside['uid'] == os.getuid() and inside['home'] == '/tmp' and inside['host_secret'] is None
            assert len(inside['caps']) == 5 and all(int(value, 16) == 0 for value in inside['caps'].values())
            for path in ['/oracle/harness.c', '/usr/local/bin/forbidden-write']:
                check = sandbox.run(box, ['/usr/bin/python3', '-I', '-S', '-c', 'from pathlib import Path;Path('+repr(path)+').write_text("forbidden")'], timeout=10)
                assert check['code'] != 0
            data = json.loads(sandbox.command(['inspect', box]).stdout)[0]
            host = data['HostConfig']
            assert host['NetworkMode'] == 'none' and host['ReadonlyRootfs'] is True
            # Podman may expand "all" into individual capability names. Check
            # every actual kernel capability set rather than a display literal.
            assert not host['CapAdd']
            assert any('no-new-privileges' in x for x in host['SecurityOpt'])
            result['containment'] = {'inside': inside, 'network': host['NetworkMode'], 'read_only_root': host['ReadonlyRootfs'],
                                     'oracle_write_rejected': True, 'root_write_rejected': True, 'host_env_absent': True}
        finally:
            if box:
                sandbox.stop(box)
            gitw.release(wt)
        baseline = archive.create_baseline(str(repo))
        evaluated = evaluator.evaluate(str(repo), baseline['candidate_id'], repeats=2)
        assert evaluated['status'] == 'succeeded'
        result['actual_evaluation'] = {'status': evaluated['status'], 'build': len(evaluated['build']), 'tests': len(evaluated['tests']),
                                       'measurements': len(evaluated['benchmarks']), 'metrics': evaluated['metrics']}
        assert not sandbox.owned and not rt.owned_worktrees and not git('status', '--porcelain')
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
