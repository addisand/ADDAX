# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Explicit host-owned state, repository, evaluator and provider capabilities.

No process environment, home discovery, endpoint or credential fallback.
Candidate code never imports this package on the host.
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import signal
import uuid


def digest(data):
    if not isinstance(data, bytes):
        data = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False, ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def private_directory(path: Path):
    path = Path(path).absolute()
    for ancestor in reversed([path, *path.parents]):
        if ancestor.is_symlink():
            raise ValueError('symlinked state ancestor')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError('state directory must be privately owned mode 0700')
    return path.resolve()


@dataclass
class Runtime:
    state: Path
    repo: Path
    worktrees: Path
    base_commit: str
    evaluator: dict
    allowed_paths: tuple[str, ...]
    sandbox: object
    provider: object | None = None
    roles: dict = field(default_factory=dict)
    context_budget_chars: int = 800000
    context_required_sources: tuple[str, ...] = ()
    context_seeds: tuple[str, ...] = ()
    context_reports: list = field(default_factory=list)
    provider_history: list = field(default_factory=list)
    owned_worktrees: dict = field(default_factory=dict)

    def __post_init__(self):
        from .context_coverage import budget, required_paths
        self.context_budget_chars = budget(self.context_budget_chars)
        self.context_required_sources = required_paths(self.context_required_sources)
        self.context_seeds = required_paths(self.context_seeds)
        self.state = private_directory(self.state)
        self.worktrees = private_directory(self.worktrees)
        self.repo = Path(self.repo).resolve(strict=True)
        if self.repo == Path(self.repo.anchor) or not (self.repo / '.git').exists():
            raise ValueError('explicit Git repository required')
        if not re.fullmatch(r'[0-9a-f]{40,64}', self.base_commit):
            raise ValueError('exact source commit required')
        if not self.allowed_paths or any(not safe_relative(p) for p in self.allowed_paths):
            raise ValueError('explicit production edit scope required')
        self.evaluator = json.loads(json.dumps(self.evaluator, allow_nan=False))
        self.evaluator_hash = digest(self.evaluator)
        for key in ('build', 'tests', 'benchmarks'):
            if not isinstance(self.evaluator.get(key), list) or not self.evaluator[key]:
                raise ValueError('frozen build, tests and benchmarks required')
        for key in ('build', 'tests', 'benchmarks', 'warmup'):
            for argv in self.evaluator.get(key, []):
                command_argv(argv)
        for child in ('generated', 'candidates', 'attempts'):
            private_directory(self.state / child)
        binding = {'repo_sha256': digest(str(self.repo)), 'base_commit': self.base_commit, 'evaluator_sha256': self.evaluator_hash,
                   'allowed_paths_sha256': digest(list(self.allowed_paths)),
                   'context_budget_chars': self.context_budget_chars, 'context_required_sources': list(self.context_required_sources), 'context_seeds': list(self.context_seeds),
                   'sandbox_identity': self.sandbox.identity() if callable(getattr(self.sandbox, 'identity', None)) else {'fixture_port': type(self.sandbox).__name__},
                   'engine_port_manifest_sha256': digest((Path(__file__).resolve().parents[1]/'PORT_MANIFEST.sha256').read_bytes())}
        marker = self.state/'STATE_BINDING.json'
        temporary = self.state/('.binding-' + uuid.uuid4().hex)
        try:
            with temporary.open('x') as f:
                f.write(json.dumps(binding, sort_keys=True))
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(temporary, marker)
            except FileExistsError:
                if marker.is_symlink() or json.loads(marker.read_text()) != binding:
                    raise ValueError('state belongs to different source/evaluator/scope')
        finally:
            temporary.unlink(missing_ok=True)

    def model(self, role):
        value = self.roles.get(role)
        if not isinstance(value, dict) or not isinstance(value.get('model'), str) or not value.get('route'):
            raise RuntimeError('explicit provider role binding unavailable')
        return value['model']

    def complete(self, role, prompt):
        self.model(role)
        if self.provider is None:
            raise RuntimeError('provider/auth port unavailable')
        result = self.provider.complete(role, prompt)
        if result.get('status') != 'completed' or not isinstance(result.get('text'), str) or result.get('model') != self.model(role):
            raise RuntimeError('provider did not return exact-model completed text')
        self.provider_history.append({'role': role, 'model': result['model'], 'evidence': result.get('evidence')})
        return result['text']

    def validate_edit(self, rel):
        if not safe_relative(rel) or not any(rel == p or rel.startswith(p.rstrip('/') + '/') for p in self.allowed_paths):
            raise ValueError('edit outside host-approved production scope')
        if any(part in {'.git', '.github', '.officelinux', '.addax', 'tests', 'test', 'oracle', 'benchmarks'} for part in Path(rel).parts):
            raise ValueError('protected evaluator/control path')
        return rel


def safe_relative(rel):
    return isinstance(rel, str) and bool(rel) and not any(ord(c) < 32 for c in rel) and '\\' not in rel and not Path(rel).is_absolute() and '..' not in Path(rel).parts


def command_argv(argv):
    if not isinstance(argv, list) or not argv or len(argv) > 32 or any(not isinstance(s, str) or not s or len(s) > 500 or '\x00' in s for s in argv):
        raise ValueError('bounded argv required')
    return argv


def git_command(argv, **kwargs):
    """Trusted Git metadata only; candidate programs always use the sandbox."""
    if not isinstance(argv, list) or not argv or argv[0] != 'git':
        raise ValueError('host execution is restricted to trusted Git argv')
    # Status/diff/apply can invoke local configuration. Runtime preparation also
    # refuses filters; these flags close hooks/monitor/transport/diff side doors.
    args = ['git', '--no-optional-locks', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
            '-c', 'protocol.allow=never', *argv[1:]]
    if 'diff' in args:
        at = args.index('diff') + 1
        args[at:at] = ['--no-ext-diff', '--no-textconv']
    kwargs.pop('env', None)
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
           'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0'}
    return settled_command(args, env=env, **kwargs)


_CURRENT = ContextVar('addax_runtime', default=None)


def runtime() -> Runtime:
    value = _CURRENT.get()
    if value is None:
        raise RuntimeError('host-owned optimizer runtime is not bound')
    return value


@contextmanager
def bind(value: Runtime):
    token = _CURRENT.set(value)
    try:
        yield value
    finally:
        _CURRENT.reset(token)


class ProcessSettlementUncertain(RuntimeError):
    """The owned creation process could not be reaped; retain resource intent."""


def settled_command(argv, **kwargs):
    """Reap an owned process group before resource reconciliation on any exit.

    No caller-supplied PID or process group is accepted. Only this Popen child
    and its new session are signalled; timeout/cancellation is never success.
    """
    timeout = kwargs.pop('timeout', None)
    check = kwargs.pop('check', False)
    if kwargs.pop('capture_output', False):
        kwargs['stdout'] = subprocess.PIPE
        kwargs['stderr'] = subprocess.PIPE
    child = None
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        try:
            child = subprocess.Popen(argv, start_new_session=True,
                                     preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_SETMASK, mask), **kwargs)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        stdout, stderr = child.communicate(timeout=timeout)
    except BaseException:
        if child is None:
            raise
        try:
            # Ignore repeated cancellation only for this bounded settlement.
            previous = {sig: signal.signal(sig, signal.SIG_IGN) for sig in (signal.SIGTERM, signal.SIGINT)}
            try:
                try:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    child.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        if child.poll() is None:
                            os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.communicate(timeout=3)
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
        except BaseException as exc:
            raise ProcessSettlementUncertain('owned process is draining') from exc
        raise
    finally:
        if child is not None:
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream is not None:
                    stream.close()
    result = subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)
    if check:
        result.check_returncode()
    return result
