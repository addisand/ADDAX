# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Rootless, immutable-image Podman port. No host execution fallback."""
from __future__ import annotations
from pathlib import Path
import json
import os
import re
import subprocess
import time
import uuid
import math
from .ports import runtime, command_argv, digest, settled_command, ProcessSettlementUncertain


class RootlessSandbox:
    kind = 'rootless-podman'

    def __init__(self, image_id: str, oracle: Path, cpus: list[int], owner: str, oracle_sha256: str):
        if not re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', image_id) or not re.fullmatch(r'[a-z0-9-]{8,80}', owner):
            raise ValueError('immutable image and owner token required')
        if not cpus or len(cpus) > 4 or any(not isinstance(n, int) or n not in os.sched_getaffinity(0) for n in cpus):
            raise ValueError('explicit available CPU set required')
        self.image = image_id.removeprefix('sha256:')
        self.oracle = Path(oracle).resolve(strict=True)
        if not self.oracle.is_dir() or self.oracle == Path(self.oracle.anchor):
            raise ValueError('bounded frozen oracle directory required')
        if any(p.is_symlink() for p in self.oracle.rglob('*')):
            raise ValueError('symlinked oracle refused')
        self.cpus = cpus
        self.owner = owner
        self.owned = {}
        self.pending = {}
        self.tools = Path(__file__).resolve().parent
        self.oracle_sha256 = oracle_sha256
        if not re.fullmatch(r'[0-9a-f]{64}', oracle_sha256) or self.oracle_digest() != oracle_sha256:
            raise ValueError('frozen oracle identity mismatch')

    def oracle_digest(self):
        files = {}
        total = 0
        for p in sorted(self.oracle.rglob('*')):
            if p.is_symlink() or not (p.is_dir() or p.is_file()):
                raise ValueError('nonregular oracle path')
            if p.is_file():
                total += p.stat().st_size
                if len(files) >= 256 or total > 8_000_000:
                    raise ValueError('oracle byte/row cap exceeded')
                files[p.relative_to(self.oracle).as_posix()] = digest(p.read_bytes())
        if not files:
            raise ValueError('empty oracle refused')
        return digest(files)

    def identity(self):
        return {'kind': self.kind, 'image_id': self.image, 'cpus': self.cpus, 'oracle_sha256': self.oracle_sha256,
                'runner_sha256': digest((self.tools/'sandbox_runner.py').read_bytes()), 'cpu_quota': 2, 'memory_bytes': 512*1024*1024}

    def command(self, args, timeout=30):
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': str(Path.home()),
               'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}',
               'DBUS_SESSION_BUS_ADDRESS': f'unix:path=/run/user/{os.getuid()}/bus'}
        return settled_command(['podman', *args], text=True, capture_output=True, timeout=timeout, env=env)

    def doctor(self):
        try:
            rootless = self.command(['info', '--format', '{{.Host.Security.Rootless}}']).stdout.strip() == 'true'
            cp = self.command(['image', 'inspect', self.image])
            info = json.loads(cp.stdout)[0] if cp.returncode == 0 else {}
            exact = info.get('Id', '').removeprefix('sha256:') == self.image
            return {'ready': rootless and exact and self.oracle_digest() == self.oracle_sha256, 'rootless': rootless, 'image_id': self.image,
                    'runner_sha256': digest((self.tools / 'sandbox_runner.py').read_bytes()),
                    'network': 'none', 'candidate_mount': 'rw', 'oracle_tools_mounts': 'ro', 'home_mount': False}
        except (OSError, ValueError, subprocess.SubprocessError, IndexError):
            return {'ready': False, 'reason': 'sandbox-unavailable', 'host_fallback': False}

    def start(self, workspace):
        if not self.doctor()['ready']:
            raise RuntimeError('rootless sandbox unavailable')
        workspace = Path(workspace).resolve(strict=True)
        if str(workspace) not in runtime().owned_worktrees:
            raise ValueError('only owned disposable candidate worktree may be mounted')
        if any(p.is_symlink() for p in workspace.rglob('*')):
            raise ValueError('symlinked candidate mount refused')
        name = 'addax-' + uuid.uuid4().hex
        args = ['run', '-d', '--rm', '--pull=never', '--name', name, '--label', 'io.addax.owner=' + self.owner,
                '--network=none', '--read-only', '--cap-drop=all', '--security-opt=no-new-privileges',
                '--userns=keep-id', '--user', f'{os.getuid()}:{os.getgid()}', '--pids-limit=128', '--memory=512m',
                '--cpus=2',
                '--tmpfs', '/tmp:rw,nosuid,nodev,size=256m,mode=1777',
                '--tmpfs', '/home/sandbox:rw,nosuid,nodev,size=16m,mode=1777',
                '-v', f'{workspace}:/workspace:rw', '-v', f'{self.oracle}:/oracle:ro',
                '-v', f'{self.tools}:/addax-tools:ro', '-w', '/workspace', '--env', 'HOME=/tmp',
                self.image, 'sleep', 'infinity']
        intent = {'name': name, 'workspace': str(workspace), 'image': self.image, 'owner': self.owner}
        self.pending[name] = intent
        journal = runtime().state/'attempts'/('sandbox-intent-'+name+'.json')
        with journal.open('x') as f:
            json.dump(intent, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        try:
            cp = self.command(args, timeout=60)
            cid = cp.stdout.strip()
            if cp.returncode or not re.fullmatch(r'[0-9a-f]{64}', cid):
                raise RuntimeError('sandbox creation failed')
            found = self._reconcile(name)
            if found != cid:
                raise RuntimeError('sandbox creation identity differs')
            self.pending.pop(name)
            return cid
        except ProcessSettlementUncertain:
            intent['unsettled'] = True
            raise
        except BaseException:
            self._settle_pending(name)
            raise

    def _reconcile(self, name):
        intent = self.pending[name]
        if intent.get('unsettled'):
            raise RuntimeError('sandbox creation process is draining')
        exists = self.command(['container', 'exists', name])
        if exists.returncode == 1:
            return None
        if exists.returncode != 0:
            raise RuntimeError('sandbox creation settlement uncertain')
        probe = self.command(['inspect', name])
        if probe.returncode:
            raise RuntimeError('sandbox creation inspection uncertain')
        info = json.loads(probe.stdout)[0]
        mounts = {m.get('Destination'): m for m in info.get('Mounts', [])}
        if info.get('Name', '').lstrip('/') != name or info.get('Image', '').removeprefix('sha256:') != self.image \
                or info.get('Config', {}).get('Labels', {}).get('io.addax.owner') != self.owner \
                or mounts.get('/workspace', {}).get('Source') != intent['workspace']:
            raise RuntimeError('foreign sandbox creation identity refused')
        cid = info['Id']
        if not re.fullmatch(r'[0-9a-f]{64}', cid):
            raise RuntimeError('invalid sandbox identity')
        self.owned[cid] = {'name': name, 'workspace': intent['workspace']}
        return cid

    def _settle_pending(self, name):
        cid = self._reconcile(name)
        if cid:
            self.stop(cid)
        self.pending.pop(name)

    def _check(self, cid):
        if cid not in self.owned:
            raise ValueError('foreign container refused')
        cp = self.command(['inspect', cid])
        data = json.loads(cp.stdout)[0] if cp.returncode == 0 else {}
        if data.get('Id') != cid or data.get('Config', {}).get('Labels', {}).get('io.addax.owner') != self.owner:
            raise ValueError('container owner changed')

    def run(self, cid, argv, extra_env=None, timeout=300):
        self._check(cid)
        if self.oracle_digest() != self.oracle_sha256:
            raise RuntimeError('frozen oracle changed')
        command_argv(argv)
        if not isinstance(timeout, int) or not 1 <= timeout <= 600:
            raise ValueError('bounded sandbox timeout required')
        args = ['exec']
        for key, value in (extra_env or {}).items():
            if key not in {'CFLAGS', 'CXXFLAGS'} or not isinstance(value, str) or len(value) > 2000 or '\x00' in value:
                raise ValueError('unapproved sandbox environment')
            args += ['--env', f'{key}={value}']
        args += [cid, '/usr/bin/taskset', '-c', ','.join(map(str, self.cpus)), '/usr/bin/python3', '-I', '-S', '/addax-tools/sandbox_runner.py', str(timeout), *argv]
        t0 = time.perf_counter()
        try:
            cp = self.command(args, timeout=timeout + 10)
        except subprocess.TimeoutExpired:
            self.stop(cid)
            raise RuntimeError('sandbox command timed out; owned sandbox stopped')
        if cp.returncode or len(cp.stdout.encode()) > 20000:
            raise RuntimeError('sandbox runner failed')
        rec = json.loads(cp.stdout)
        if set(rec) != {'code', 'seconds', 'max_rss_kib', 'stdout', 'stderr'}:
            raise RuntimeError('invalid sandbox runner envelope')
        if type(rec['code']) is not int or type(rec['max_rss_kib']) is not int or rec['max_rss_kib'] < 0 or not isinstance(rec['seconds'], (int, float)) \
                or isinstance(rec['seconds'], bool) or not math.isfinite(rec['seconds']) or rec['seconds'] < 0 \
                or not all(isinstance(rec[k], str) for k in ('stdout', 'stderr')):
            raise RuntimeError('invalid sandbox measurements')
        rec['host_elapsed_seconds'] = time.perf_counter() - t0
        return rec

    def stop(self, cid):
        if cid not in self.owned:
            raise ValueError('foreign container refused')
        exists = self.command(['container', 'exists', cid])
        if exists.returncode == 1:
            self.owned.pop(cid)
            return
        if exists.returncode != 0:
            raise RuntimeError('owned sandbox cleanup could not be confirmed')
        self._check(cid)
        cp = self.command(['rm', '-f', cid], timeout=30)
        if cp.returncode:
            raise RuntimeError('owned sandbox cleanup failed; work is draining')
        self.owned.pop(cid)

    def close(self):
        for name in list(self.pending):
            self._settle_pending(name)
        for cid in list(self.owned):
            self.stop(cid)


def image_ready():
    return runtime().sandbox.doctor().get('ready', False)


def start(workspace):
    return runtime().sandbox.start(workspace)


def run(name, argv, extra_env=None, timeout=300):
    return runtime().sandbox.run(name, argv, extra_env, timeout)


def stop(name):
    return runtime().sandbox.stop(name)
