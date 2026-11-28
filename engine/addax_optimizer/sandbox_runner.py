#!/usr/bin/python3
# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Trusted read-only runner derived from ol-run.py; only runs inside sandbox."""
import json
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time


def main():
    timeout = int(sys.argv[1])
    argv = sys.argv[2:]
    if not argv or not 1 <= timeout <= 600:
        raise ValueError('bounded command required')
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/tmp', 'LANG': 'C.UTF-8'}
    for key in ('CFLAGS', 'CXXFLAGS'):
        if key in os.environ:
            env[key] = os.environ[key]
    with tempfile.TemporaryFile(dir='/tmp') as out, tempfile.TemporaryFile(dir='/tmp') as err:
        t0 = time.perf_counter()
        p = subprocess.Popen(argv, stdout=out, stderr=err, env=env, start_new_session=True)
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            code = 124
        sec = time.perf_counter() - t0
        def tail(f):
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4000))
            return f.read().decode('utf-8', errors='replace')
        rec = {'code': code, 'seconds': sec, 'max_rss_kib': resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
               'stdout': tail(out), 'stderr': tail(err)}
    print(json.dumps(rec, separators=(',', ':'), allow_nan=False))


if __name__ == '__main__':
    main()
