# Linux child-process timing and capability boundary

The native optimizer requires a dedicated single-threaded Linux Python runner
with `/proc/self/task`, `os.pidfd_open`, selectable PIDFDs and POSIX signal masks.
The container kernel and syscall policy must permit PIDFD creation; a Python
version exposing the function alone does not establish capability. The runner
probes its own PIDFD before launching the evaluated command. Unsupported or
blocked capability fails closed, with no timed-wait or platform fallback.
A binding failure after launch attempts to settle only the owned child; uncertain
settlement retains container authority and must not be reported as successful.

Do not call this runner from a threaded host application. It is a dedicated
executable: before launch it requires exactly one kernel thread. Its child starts
a new session and restores the inherited signal mask before exec. TERM/INT are
blocked across creation/binding and across known-exit reap plus return-code
registration, so a pending stop cannot open a PID/PGID reuse window. Cleanup can
signal only its own unreaped session; no caller-supplied PID or process group is
accepted. A bounded cleanup failure is uncertainty, not proof of quiescence.

## Measurement meaning

`seconds` is monotonic elapsed time from immediately before process creation to
observation of that same child's PIDFD exit readiness. Readiness observed beyond
the monotonic deadline is a timeout, even when select reports ready. Blocking
reap occurs only after known exit. This removes CPython's POSIX timed-wait polling
staircase; it does not measure kernel-only compute time, subtract launch overhead,
or make a noisy workload precise. Keep build, warmup, timed work and model wait
separate. Candidate stdout is not an authoritative time or RSS observation.

The five-field result remains `code`, `seconds`, `max_rss_kib`, `stdout`, `stderr`.
stdout and stderr use file-backed temporary output and retain their last 4,000
bytes decoded with replacement. Large command output can still consume container
temporary storage and must be bounded by the enclosing sandbox/resource policy.
RSS is Linux `getrusage(RUSAGE_CHILDREN).ru_maxrss` in KiB: a child high-water
observation for the dedicated runner, not total container memory or a sum of
concurrent descendants' peaks. It is not a model-memory measurement.

## Verification and migration

The first command runs portable fake-syscall regressions without launching or
signalling host jobs. The second runs the complete engine suite, including
disposable owned Python/Git fixtures:

```sh
python3 -B -I -S engine/tests/test_pidfd_runner.py
python3 -B -I -S engine/run_tests.py
```

Tests include pending-stop creation/binding/reap races, the kernel-reaped but
return-code-not-yet-recorded gap, late-ready deadline rejection, unsupported
prelaunch capability, postlaunch binding failure, descriptor closure, bounded
file tails, timeout/cancellation and preservation of foreign process identities.
Physical capability/precision must be qualified separately for the exact existing
image, kernel and syscall policy. Do not infer it from these deterministic mocks.

This change alters the admitted port and runner identities. Use a fresh private
state root/archive for measurements; retain previous tags, archives and raw
results. Do not combine measurements from the old and corrected meter under one
identity or silently resume an old archive.

## Scoped qualification, 29 November 2026

The exact corrected runner was independently reviewed and exercised in an
existing isolated rootless Linux image. Thirty controlled same-child samples
across ten sleep doses had per-dose median absolute deviation from an independent
PIDFD observation of 0.123–0.176 ms (every individual deviation <0.206 ms).
A/A, approximately 2x dose response, descriptor and owned-lifecycle controls passed.
These are bounded observations on that environment, not portable latency promises.
The portable distribution adds fake regressions and documentation around those
same runner bytes; it is not a new physical qualification of every packaged file.

A zero-model replay of one archived synthetic C candidate, retaining its original
fixed work and oracle, produced a 1.3000x whole-child median speedup across 31
alternating pairs under the corrected meter. Earlier roughly 114 ms polling-based
results remain preserved and are not evidence of equal kernel speed. This replay
is a historical control, not representative-project optimization, promotion,
commercial parity, a C++ benefit or a general performance claim. Separate real
project calibration and hidden-holdout qualification remain necessary.
