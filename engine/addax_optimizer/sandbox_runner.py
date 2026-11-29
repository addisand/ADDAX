#!/usr/bin/python3
# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Dedicated single-thread Linux PIDFD runner; file-backed outputs, no polling.

The process must be single-threaded before preexec_fn restores the inherited
signal mask in its new child. It is an isolated executable, not a threaded API.
Only its own unreaped Popen session can be signalled. No supplied PID is used.
"""
import json
import os
import resource
import select
import signal
import subprocess
import sys
import tempfile
import time

STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT}


class Cancelled(BaseException):
    def __init__(self, signum):
        self.signum = signum


class CleanupUncertain(RuntimeError):
    pass


def cancel(signum, _frame):
    raise Cancelled(signum)


class OwnedChild:
    def __init__(self):
        self.process = None
        self.pidfd = None

    def wait_exit(self, deadline):
        if self.pidfd is None:
            raise CleanupUncertain('owned exit handle unavailable')
        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise subprocess.TimeoutExpired('owned command', 0)
            ready, _, _ = select.select([self.pidfd], [], [], remaining)
            if ready:
                observed = time.perf_counter()
                if observed > deadline:
                    raise subprocess.TimeoutExpired('owned command', 0)
                # Keep TERM/INT blocked across kernel waitpid AND Popen's
                # returncode registration. A pending stop can run only after
                # ownership state says the leader has been reaped.
                previous = signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
                try:
                    code = self.process.wait()
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, previous)
                return code, observed

    def settle(self):
        if self.process is None or self.process.returncode is not None:
            return
        # The leader is still unreaped: its PID/PGID cannot have been reused.
        # Ignore repeated stop signals only during this bounded owned cleanup.
        signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
        for sig in STOP_SIGNALS:
            signal.signal(sig, signal.SIG_IGN)
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if self.pidfd is None:
            try:
                self.pidfd = os.pidfd_open(self.process.pid, 0)
            except OSError as exc:
                raise CleanupUncertain('post-launch exit binding failed') from exc
        try:
            self.wait_exit(time.perf_counter() + 5)
        except BaseException as exc:
            raise CleanupUncertain('owned reap not confirmed; retain container authority') from exc

    def close(self):
        if self.pidfd is not None:
            os.close(self.pidfd)
            self.pidfd = None


def run(argv, timeout):
    if not argv or not 1 <= timeout <= 600:
        raise ValueError('bounded command required')
    # preexec_fn is safe only in this dedicated one-kernel-thread executable.
    if len(os.listdir('/proc/self/task')) != 1:
        raise RuntimeError('single-threaded dedicated runner required')
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/tmp', 'LANG': 'C.UTF-8'}
    for key in ('CFLAGS', 'CXXFLAGS'):
        if key in os.environ:
            env[key] = os.environ[key]
    owned = OwnedChild()
    previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
    previous_handlers = {}
    try:
        for sig in STOP_SIGNALS:
            previous_handlers[sig] = signal.signal(sig, cancel)
        # Capability/syscall gate before launch, not a portability fallback.
        probe = os.pidfd_open(os.getpid(), 0)
        os.close(probe)
        with tempfile.TemporaryFile(dir='/tmp') as out, tempfile.TemporaryFile(dir='/tmp') as err:
            t0 = time.perf_counter()
            try:
                owned.process = subprocess.Popen(
                    argv, stdout=out, stderr=err, env=env, start_new_session=True,
                    preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask))
                owned.pidfd = os.pidfd_open(owned.process.pid, 0)
                # A pending TERM/INT is delivered inside this protected try only
                # after the child/exit handle has been bound.
                signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
                code, observed = owned.wait_exit(t0 + timeout)
                sec = observed - t0
            except subprocess.TimeoutExpired:
                sec = time.perf_counter() - t0
                owned.settle()
                code = 124
            except Cancelled as exc:
                sec = time.perf_counter() - t0
                owned.settle()
                code = 128 + exc.signum
            except BaseException:
                owned.settle()
                raise
            def tail(f):
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 4000))
                return f.read().decode('utf-8', errors='replace')
            return {'code': code, 'seconds': sec,
                    'max_rss_kib': resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                    'stdout': tail(out), 'stderr': tail(err)}
    finally:
        # No pending stop may interrupt descriptor/handler ownership cleanup.
        signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
        try:
            owned.close()
        finally:
            for sig, handler in previous_handlers.items():
                signal.signal(sig, handler)
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)


def main():
    rec = run(sys.argv[2:], int(sys.argv[1]))
    print(json.dumps(rec, separators=(',', ':'), allow_nan=False))


if __name__ == '__main__':
    main()
