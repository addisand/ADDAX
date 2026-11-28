# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
# Optional external xxHash command adapter; no xxHash implementation is bundled.
#!/usr/bin/env python3
from __future__ import annotations
import json, re, subprocess, sys
cmd=['./xxhsum','-b','-i5','-B1048576']
p=subprocess.run(cmd,text=True,capture_output=True,timeout=120)
if p.returncode: print(p.stderr,file=sys.stderr); raise SystemExit(p.returncode)
text=(p.stdout+'\n'+p.stderr).replace('\r','\n')
vals=[float(x) for x in re.findall(r'\(([0-9.]+) MB/s\)',text)]
if not vals: raise SystemExit('no throughput values parsed')
vals=vals[-max(1,min(len(vals),64)):]
print(json.dumps({'throughput':min(vals),'throughput_median_mb_s':sorted(vals)[len(vals)//2],
                  'throughput_max_mb_s':max(vals),'variants':len(vals)},sort_keys=True,separators=(',',':')))
