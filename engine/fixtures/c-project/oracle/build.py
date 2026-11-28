# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Frozen external build recipe; candidates cannot replace this file."""
from pathlib import Path
import os
import shlex
import subprocess

flags = shlex.split(os.environ.get('CFLAGS', '-O2 -std=c11 -Wall -Wextra -Werror'))
for mode, name in [('TEST_MODE', 'addax-test'), ('BENCH_MODE', 'addax-bench')]:
    subprocess.run(['/usr/bin/cc', *flags, '-I/workspace', '-D'+mode, '/oracle/harness.c', '/workspace/sum.c', '-o', '/workspace/'+name], check=True)
