#!/usr/bin/env python3
"""Explicit real-resource creation cancellation/timeout and foreign witnesses."""
from pathlib import Path
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import uuid
sys.dont_write_bytecode = True
sys.pycache_prefix = '/dev/null'
ROOT = Path(__file__).resolve().parents[1]
# The explicit physical harness itself is never part of candidate execution.
import runpy
if not runpy.run_path(str(ROOT/'addax_optimizer/admission.py'))['verify'](ROOT)['ready']:
    raise SystemExit('engine_provenance_unbound')
sys.path.append(str(ROOT))
from addax_optimizer.ports import Runtime, bind, digest, settled_command
from addax_optimizer import git_workbench as gitw
from addax_optimizer.optimizer_sandbox import RootlessSandbox
from addax_optimizer.worker import Cancelled


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--cpus', required=True)
    a = parser.parse_args()
    root = Path(a.root)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    fixture = ROOT/'fixtures/c-project'
    shutil.copytree(fixture/'project', root/'project')
    shutil.copytree(fixture/'oracle', root/'oracle')
    repo = root/'project'
    original_git = gitw.command
    def git(*args):
        return original_git(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()
    for args in [('init','-q','-b','main'), ('config','user.name','Synthetic fixture'), ('config','user.email','fixture@example.invalid'),
                 ('config','commit.gpgsign','false'), ('add','.'), ('commit','-qm','frozen fixture')]:
        git(*args)
    oracle_hash = digest({p.relative_to(root/'oracle').as_posix(): digest(p.read_bytes()) for p in sorted((root/'oracle').rglob('*')) if p.is_file()})
    sandbox = RootlessSandbox(a.image, root/'oracle', list(map(int,a.cpus.split(','))), 'creation-'+uuid.uuid4().hex, oracle_hash)
    rt = Runtime(root/'state',repo,root/'worktrees',git('rev-parse','HEAD'),
                 {'build':[['build']], 'tests':[['test']], 'benchmarks':[['bench']]}, ('sum.c',), sandbox)
    foreign_process = subprocess.Popen(['/usr/bin/python3','-I','-S','-c','import time;time.sleep(120)'])
    original_sandbox = sandbox.command
    results = []
    # A separate owned child creates a REAL Git worktree or Podman container,
    # then blocks before the creation callback returns. The marker is written
    # only after actual creation succeeded. Cancellation signals this harness;
    # settled_command must reap that child before reconciliation.
    def delayed(argv, mode, marker, env=None):
        code = ('import subprocess,time,os,signal\nfrom pathlib import Path\n'
                'p=subprocess.run('+repr(argv)+',capture_output=True,text=True,env='+repr(env)+')\n'
                'assert p.returncode==0,p.stderr\n'
                'Path('+repr(str(marker))+').write_text(p.stdout)\n'
                + ('os.kill('+str(os.getpid())+',signal.SIGTERM)\n' if mode=='cancel' else '') + 'time.sleep(60)\n')
        return settled_command(['/usr/bin/python3','-I','-S','-c',code],capture_output=True,text=True,timeout=4 if mode=='timeout' else 15)
    previous = signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(Cancelled()))
    try:
        with bind(rt):
            for mode in ['timeout','cancel']:
                marker = root/('git-'+mode+'-created')
                def git_creation(argv, **kwargs):
                    if 'worktree' in argv and 'add' in argv:
                        assert rt.owned_worktrees, 'intent must precede mutation'
                        return delayed(argv, mode, marker)
                    return original_git(argv,**kwargs)
                gitw.command = git_creation
                try:
                    try:
                        gitw.worktree_create(str(repo),'cancel-check')
                        raise AssertionError('creation unexpectedly completed')
                    except (subprocess.TimeoutExpired, Cancelled):
                        pass
                finally:
                    gitw.command = original_git
                assert marker.exists() and not rt.owned_worktrees
                assert not list(rt.worktrees.iterdir())
                assert 'addax/cancel-check-' not in git('branch','--list')
                results.append({'kind':'worktree','mode':mode,'real_resource_created_before_return':True,'owned_cleanup_confirmed':True})
                wt = gitw.worktree_create(str(repo),'container-check')
                marker = root/('podman-'+mode+'-created')
                def podman_creation(args,timeout=30):
                    if args[0]=='run':
                        assert sandbox.pending, 'intent must precede mutation'
                        env={'PATH':'/usr/bin:/bin','HOME':str(Path.home()),'XDG_RUNTIME_DIR':f'/run/user/{os.getuid()}',
                             'DBUS_SESSION_BUS_ADDRESS':f'unix:path=/run/user/{os.getuid()}/bus'}
                        return delayed(['/usr/bin/podman',*args],mode,marker,env)
                    return original_sandbox(args,timeout)
                sandbox.command = podman_creation
                try:
                    try:
                        sandbox.start(Path(wt['worktree']))
                        raise AssertionError('creation unexpectedly completed')
                    except (subprocess.TimeoutExpired, Cancelled):
                        pass
                finally:
                    sandbox.command = original_sandbox
                cid = marker.read_text().strip()
                assert len(cid)==64 and original_sandbox(['container','exists',cid]).returncode==1
                assert not sandbox.owned and not sandbox.pending
                gitw.release(wt)
                results.append({'kind':'container','mode':mode,'real_resource_created_before_return':True,'owned_cleanup_confirmed':True})
            # Replace the intended worktree's registry identity during creation.
            # Reconciliation MUST retain, not force-delete, that foreign resource.
            def foreign_worktree(argv, **kwargs):
                if 'worktree' in argv and 'add' in argv:
                    argv=list(argv); argv[argv.index('-b')+1]='foreign-fixture'
                    result=original_git(argv,**kwargs)
                    assert result.returncode==0
                    raise subprocess.TimeoutExpired(argv,1)
                return original_git(argv,**kwargs)
            gitw.command=foreign_worktree
            try:
                try:
                    gitw.worktree_create(str(repo),'foreign-check')
                    raise AssertionError('foreign creation unexpectedly admitted')
                except RuntimeError as exc:
                    assert 'foreign worktree' in str(exc)
            finally:
                gitw.command=original_git
            rec=next(iter(rt.owned_worktrees.values()))
            assert Path(rec['worktree']).exists() and git('rev-parse','refs/heads/foreign-fixture')==rt.base_commit
            # Only the fixture, outside the production cleanup controller, owns
            # this deliberately foreign resource and is authorized to remove it.
            git('worktree','remove','--force',rec['worktree']); git('branch','-D','foreign-fixture')
            rt.owned_worktrees.clear()
            wt=gitw.worktree_create(str(repo),'foreign-container')
            foreign_owner='foreign-'+uuid.uuid4().hex
            created=[]
            def foreign_container(args,timeout=30):
                if args[0]=='run':
                    args=list(args); args[args.index('--label')+1]='io.addax.owner='+foreign_owner
                    cp=original_sandbox(args,timeout); assert cp.returncode==0
                    created.append(cp.stdout.strip())
                    raise subprocess.TimeoutExpired(args,1)
                return original_sandbox(args,timeout)
            sandbox.command=foreign_container
            try:
                try:
                    sandbox.start(Path(wt['worktree']))
                    raise AssertionError('foreign container unexpectedly admitted')
                except RuntimeError as exc:
                    assert 'foreign sandbox' in str(exc)
            finally:
                sandbox.command=original_sandbox
            cid=created[0]
            assert original_sandbox(['container','exists',cid]).returncode==0
            assert json.loads(original_sandbox(['inspect',cid]).stdout)[0]['Config']['Labels']['io.addax.owner']==foreign_owner
            try:
                sandbox.close()
                raise AssertionError('uncertain foreign resource reported settled')
            except RuntimeError:
                pass
            assert sandbox.pending, 'unsettled intent must retain draining authority'
            original_sandbox(['rm','-f',cid]); sandbox.pending.clear()
            gitw.release(wt)
            os.kill(foreign_process.pid,0)
            results.append({'foreign_worktree_retained':True,'foreign_container_retained':True,'foreign_process_alive':True,'uncertain_cleanup_not_settled':True})
            assert not rt.owned_worktrees and not sandbox.owned and not sandbox.pending
    finally:
        signal.signal(signal.SIGTERM,previous)
        gitw.command=original_git; sandbox.command=original_sandbox
        foreign_process.terminate(); foreign_process.wait(timeout=5)
    print(json.dumps({'status':'passed','cases':results},indent=2))

if __name__=='__main__':
    main()
