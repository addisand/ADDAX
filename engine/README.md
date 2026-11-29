# Native composite optimizer

This is ADDAX's reusable port of Andrew Addison's composite Darwin–Gödel
optimization lineage. Its recovered components jointly provide goal compilation
and critic scoring, repository dependency packing, parent-materialized structured
mutations, triad generation/crossover, persistent ancestry and Pareto selection,
compiler genetic search, and alternating A/B comparison with seeded bootstrap.
It is not a separate third-party DGM implementation.

The source identity is recorded in `SOURCE_PROVENANCE.json`: the verified
1 November snapshot plus the recovered compiler, comparison and benchmark-wrapper
components. Original source hashes and retained algorithm-definition hashes are
included. The historical private snapshot supplied no public license; this public
port uses the copyright owner's current MIT authorization in [LICENSE](LICENSE).
The root project's Ethan Rogers attribution and license remain intact. Historical
chat text, unported host files, private patch artifacts, runtime databases, credentials and machine
configuration are not part of this package.

## Implemented boundary

The Python package is `addax_optimizer`; Node controls providers and process
scheduling. Python algorithms use injected state/repository/worktree/sandbox/
provider ports, with no hardcoded model, gateway or home-directory discovery.
Providers use the existing typed OpenAI Responses, Anthropic Messages and Qwen
chat executors, or explicit host-mediated bridges. Credential values remain in
the Node parent and are never sent to Python or candidate containers.

`ProjectOptimizer` launches distinct owned Python processes through the bounded
Node coordinator. Independent proposals can overlap; writer scopes and model
slots are leased. Complete timed evaluation jobs hold an exclusive benchmark
lease, including their build/test/warmup preparation. There is one active project
controller per Node process. These cooperative leases do not coordinate unrelated
controller processes or preempt external workloads.

Actual source edits use the recovered structured protocol: materialize the first
parent, supply other parents as context, require exact old-block matches, and
store the child diff against the original source HEAD. The archive retains
rejected attempts and suboptimal ancestors. Crossover records both parent IDs.
An exact-HEAD baseline is explicitly tagged separately and never counted as a
generated proposal. No-diff and zero-proposal runs cannot report optimization
success.

The original compiler gene order, seeded random/crossover/mutation/elitism,
fitness policy, dependency closure/packing, Pareto policy and bootstrap remain
intact. Compiler evaluation now starts a sandbox and passes its ID to the newer
evaluator API. The legacy absolute xxHash wrapper path is replaced by the frozen
manifest command `['addax-tool:xxhash-bench']`, resolving to the read-only packaged
wrapper inside the container. The external xxHash implementation/binary is not
bundled; retain its own notices if independently supplied.

## Readiness and workflow

Requirements: Node.js 24.15+, Linux with Python 3.11+, Git, and an operator-reviewed
rootless Podman image containing a C toolchain, Python and taskset. The dedicated
single-thread runner also requires Linux PIDFD capability and allowed syscalls;
see [timing, RSS and migration requirements](LINUX-METER.md). Image selection
uses an exact immutable local image ID. There is no pull, installation, model-load
or host-execution fallback. The qualified deployment image and storage are
experiment evidence, not baked-in portable defaults.

An optional [Containerfile](sandbox/Containerfile) accepts an explicit digest-pinned
Ubuntu-compatible base for an operator-initiated build. Record/review the resulting
local image ID before using it. The recipe installs distribution packages and is
not a claim of bit-for-bit reproducibility across changing package mirrors. The
optimizer itself always uses the configured existing immutable image with
`--pull=never`; this bundle performed no image build or download.

```sh
node engine/addax.mjs doctor --config /path/to/private-plan.json
node engine/addax.mjs optimise-project --config /path/to/private-plan.json
```

Plans explicitly provide source repository/commit, private state/worktree roots,
external oracle directory and its file-tree hash, frozen evaluator argv,
production edit paths, sandbox image/CPUs, provider routes and role assignments,
goal, candidate/repeat limits and provider-call authorization. State must be
outside the repository, oracle and engine package. Doctor performs no provider
requests or state/worktree creation. Missing engine/provenance, source/sandbox
prerequisites, credential/callback bindings or a retained run lock fail closed.
Credential presence is not proof of a working account or serving model; live
canaries remain distinct qualification work.

The programmatic entrypoint is `ProjectOptimizer` in `controller.mjs`; trusted
host code may supply explicit bridge callbacks. JSON plans cannot supply commands
for the controller, arbitrary child interpreters, environment overrides, PIDs or
automatic approvals. Build/test argv is host-owned evaluator data executed only
inside the sandbox. Provider responses can propose source changes, not alter the
provider registry, coordinator, evaluator or runtime permissions.

The opt-in project workflow evaluates an exact baseline, generates bounded
portfolio proposals, builds/tests/measures them, performs crossover where two
valid parents exist, requests advisory criticism, optionally evaluates compiler
genomes, and records a paired comparison and the original Pareto archive. It
never changes the original source branch, commits or promotes. Results remain
`review-required` with zero accepted candidates until a separate lead decision.

## Isolation, cancellation and evidence

Candidate execution uses an existing rootless image with network disabled,
dropped capabilities, no-new-privileges, read-only root, bounded CPU/memory/PIDs,
one writable disposable worktree, and read-only oracle/tools. No host home,
credential store or control-state directory is mounted. CPU affinity follows the
original taskset mechanism under a CPU quota; it is not a delegated cgroup-cpuset
guarantee. Candidate code cannot edit its oracle or change controller settings.
Candidate benchmark JSON cannot use runner-owned time, RSS, build or artifact
metric names; such collisions reject the evaluation. Other custom metrics remain
explicitly self-reported candidate data, not independent runner observations.

State is privately owned and bound to source/evaluator/scope, image, CPUs, runner
and admitted port version, preventing incompatible measurements sharing an archive. Immutable
attempt records, proposal patches, provider metadata and job ownership
descriptors are retained. stdout is a bounded metadata summary; full traces stay
in the explicit private state root. Cancellation signals only owned child
handles. Resource intent is recorded before creation. The single-threaded Python
worker settles its owned creation process group before reconciling the exact
container owner/name/mount/image or Git worktree registry/branch/base identity.
Cancellation and timeout cannot report settled while an owned resource or an
uncertain creation remains. Foreign identities are retained, never force-deleted.
Unknown remote inference or uncertain cleanup remains draining, retaining
leases and the run lock. Trusted host code can acknowledge quiescence through
owned controller handles; a new CLI process does not steal or silently clear a
stale lock. Cross-process recovery is not automated.

Engine admission checks the pinned composite lineage and complete reviewed port
inventory plus the eight existing Node provider/coordinator/host-permission
boundary sources before launching Python. It does not automatically repair or
regenerate an altered inventory.
Python entrypoints use isolated/no-site execution and avoid project module
shadowing and ambient bytecode caches. The verifier is loaded as an explicit
source file before package imports. Every regular runtime file must appear in the
reviewed inventory; unsupported native extensions and other unlisted artifacts
fail admission. Only regular `.pyc` files under `__pycache__` are inert exceptions,
with bytecode reads redirected away by the isolated entrypoints; symlinks and
other cache payloads are rejected. Context scanning refuses escaping
symlinks and excludes known private configuration stores. Operators still choose
what repository content may be shared with each provider.

## Verification and practical limits

`contextBudgetChars` is an optional native JSON-plan/API field, default `800000`,
with integer bounds `1..800000`. The CLI also accepts `--context-budget-chars N`;
a conflicting explicit JSON value rejects rather than silently overrides.
Omitted and explicit `800000` normalize identically. The effective budget, source/
seed requirements and packing seeds bind the private archive; use fresh state
for this admitted port, preserving older state/results rather than rebinding them.

```sh
node engine/addax.mjs doctor --config /path/to/private-plan.json --context-budget-chars 100000
```

The original whole-file packer, ordering, dependency closure and valid prompt
remain unchanged. Native admission requires complete content of the explicit
source and seeds plus the original resolver's LOCAL dependency closure, including
on the materialized first-parent workspace immediately before each provider ask
and parser retry. Selected headers, tests, path/function mentions or forged file
markers cannot stand in for an omitted implementation. Missing/oversized sources,
unsafe paths, source changes or non-UTF8 required content reject before provider
dispatch. No replacement decoding or automatic truncation claims coverage.

Doctor reports bounded relative required/selected/missing paths, counts, source
identities, required-budget lower bound, actual packed block characters and
joined-context Unicode/UTF8 sizes without printing source or credentials. It
remains useful with missing credentials/sandbox, while those readiness gates
still fail closed. Its baseline preview never grants future runtime admission;
parents can change content and dependencies. The original static regex graph
does not prove external/system, unresolved-import, preprocessor or build-system
resolution. A required-budget lower bound alone does not guarantee that the
original greedy ordering selects every required file; inspect actual admission.

For ordinary generation, budget characters mean Python Unicode codepoints in
original file blocks (the legacy `selected_bytes` name counts characters).
Original universal-newline text semantics are retained and raw file identities
are checked; invalid UTF8 is rejected, not silently discarded. Joined blocks
add separator characters. UTF8 bytes, framed prompt bytes, serialized wire bytes,
route input limits and measured model tokens are independent quantities. Doctor
cannot fabricate a future parent UUID, actual wire request, tokenization or TTFT.
For two pinned offline source checks, complete cJSON required 96,847 block chars /
96,848 joined chars and xxHash 279,655 /279,656; these are source-specific evidence,
not portable defaults or live performance claims.

Crossover preserves its original direct-source prompt. Each materialized parent
and base must actually supply the required local source closure. A multi-file
closure missing from that prompt fails `crossover_context_incomplete`; increasing
the budget cannot insert absent dependencies. There is no silent augmentation or
fallback. Crossover's budget applies to aggregate supplied parent/base source
strings plus original parent separators, not separately per parent. Framing is
reported separately. A later source-complete crossover protocol needs explicit
review. Ordinary pipeline rejection retains normal private attempt evidence and
cannot claim optimization success.

Eligible source paths are checked before original graph/packer reads; captured
file reads use no-follow directory/file descriptors and exact identities.
Direct parent/base and critic text is also obtained through that confined read
seam before content access, including an archive-tagged empty baseline patch.
Ordinary critic reads retain their existing semantics; this does not introduce a
new critic context budget.
Re-reading before asks detects cooperative source changes. This is not an atomic
cross-file filesystem snapshot or an OS lock against arbitrary external writers;
there remains a narrow check-to-dispatch race. Use owned isolated worktrees and
cooperative writer leases; untrusted concurrent modification is not qualified.

The dated [engineering case study](../docs/ENGINEERING-CASE-STUDY.md) records separate
real-project baseline and live-route evidence. A protocol fixture, a completed
proposal or a passing correctness test alone does not demonstrate a project
speedup. Live Claude verification remains deferred in the owner's qualification.

```sh
python3 -B engine/build_manifest.py
python3 -B -I -S engine/run_tests.py
node --test engine/tests/controls.test.mjs engine/tests/context.test.mjs
```

The original-derived golden tests cover seeded compiler genomes and full
generations, goal scoring, dependency packing, parent-materialized edits,
archive/Pareto semantics and seed-42/4,000-sample bootstrap. The saved historical
31-pair comparison is replayed in private qualification evidence rather than
shipping private experiment state.

The explicit physical probes require a fresh owned scratch path, available CPUs
and an already-reviewed local image; they never fetch an image or model:

```sh
python3 -B -I -S engine/tests/rootless_probe.py --root /owned/ssd/fresh-probe --image REVIEWED_IMAGE_ID --cpus AVAILABLE_CPUS
python3 -B -I -S engine/tests/creation_probe.py --root /owned/ssd/fresh-creation --image REVIEWED_IMAGE_ID --cpus AVAILABLE_CPUS
node engine/tests/integration.mjs --root /owned/ssd/fresh-run --image REVIEWED_IMAGE_ID --cpus AVAILABLE_CPUS
```

The distributable C example is a synthetic workflow fixture. Its external oracle
tests 4,097 input lengths. Actual rootless build/test rejection, warmups,
measurements, two-parent crossover, compiler search, real Python-process overlap,
three **local protocol fixtures**, zero-candidate rejection and source-head
preservation are tested. These establish control/conformance behavior, not live
OpenAI/Claude/Qwen model quality or representative optimization gains. Bootstrap
confidence is numerical evidence within its frozen workload, not automatic
permission to promote. Commercial parity and full-window model usefulness remain
unproven. No representative hotspot profile justifies a C++ engine rewrite here.
