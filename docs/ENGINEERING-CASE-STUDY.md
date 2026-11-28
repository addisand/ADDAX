# ADDAX engineering case study

*Engineering AI assisted optimisation through evidence and control*

Andrew Addison | 28 November 2026

## Executive perspective

ADDAX brings empirical software optimisation together with controlled AI assisted engineering. The project combines an existing evolutionary optimisation system with a development workflow founded on Ethan Rogers' Codex on Crack. Its engineering contribution is to make candidate generation, measurement, execution authority and acceptance explicit enough to inspect and test.

I set the project direction, architecture priorities and acceptance requirements. The objective is to explore improvements across source code, dependencies and compiler settings while retaining evidence of what changed and why a candidate was accepted. AI workers assist implementation and review; they do not replace the owner's decisions about scope, access, cost or release.

As of core qualification on 28 November, the recovered composite optimizer is integrated as a reusable first party package, CLI and API. Its original algorithms passed seeded conformance checks. The accepted bundle passed 361 Node tests, 18 Python tests and 77 legacy tests, with no skips. A real isolated C workflow exercised generation, correctness gates, crossover and paired measurement. Live provider portfolio qualification and representative optimisation gains remain ongoing work.

## The engineering challenge

Whole program optimisation changes several things at once. A faster loop may increase memory use; compiler flags may alter numerical behaviour; a file extraction may change the dependency graph and the context needed for the next candidate. Passing a small test suite cannot settle all of those questions.

The project therefore treats optimisation as a constrained experiment. A candidate needs a defined parent, a bounded edit scope, an executable correctness test and a workload that measures the intended objective. An execution controller also needs to know which worker owns each resource and when cancellation has actually finished.

## Architecture and design principles

The architecture separates the search policy from its authority to act. The recovered engine proposes and evaluates descendants. Typed executor interfaces describe provider requests and results. A coordinator manages dependencies and cooperative resource leases. Independent review determines whether the resulting evidence supports integration.

| Component | Position at 28 November 2026 |
| --- | --- |
| Evolutionary optimizer | Original composite algorithms ported and conformance checked |
| Native control foundation | Reviewed protocols, budgets, ownership and isolation gates passed |
| Product qualification | Synthetic workflow qualified; live portfolio and representative gains ongoing |

<!-- pagebreak -->

## Computer science methods and their application

![Conceptual portable integration workflow](media/addax-architecture.svg)

Figure 1 Conceptual portable integration of the recovered search components and the reviewed control foundation

### Evolutionary and genetic search

The existing system represents proposed changes as candidate genomes. Source mutations can affect several production files; a compiler genome selects optimisation, architecture, link time and related flags. A population supplies alternative implementations rather than committing the search to the first plausible answer.

Selection uses executable results. The compiler tuner ranks successful genomes using measured runtime, memory and artifact size. Crossover combines genes from parents, and mutation changes selected genes to explore alternatives. The compiler records retain 16 successful evaluations across two generations, providing a reference for portable conformance.

The source evolution lane also records parent relationships. Its structured edit protocol materializes the first parent's patch in a disposable worktree before asking for a descendant. Additional parents provide context. The model returns exact file and block replacements; the host checks that each old block matches once and lets Git produce the authoritative patch against the baseline. Inherited edits therefore remain part of the child's genome.

### Ancestry and multiobjective selection

The candidate archive associates patches with parent identities, evaluation state and measured results. Pareto selection retains candidates that are not dominated across the configured objectives. For example, a lower memory candidate can remain useful even when a different candidate is faster. The compiler tuner uses a separate weighted ranking rule.

Natural language objectives are compiled into measurable goals where possible. Requests such as faster, less memory and smaller artifacts map to wall time, peak resident memory and file size. Static signals and model criticism supply additional evidence for qualitative goals such as maintainability, alongside executable tests.

### Dependency graphs and context packing

The context builder constructs a graph from local imports and includes, computes dependency closure from selected files, and adds relevant build and test context within a budget. It rebuilds that view from the candidate workspace, allowing a descendant's changed dependencies to influence subsequent prompts.

This is heuristic source analysis, not complete semantic analysis. Conditional imports, generated code and indirect dependencies can be missed. Character budgets and estimated token counts guide packing. Seeded conformance fixtures preserve the packer's reference behaviour; larger repository qualification must expose omissions.

<!-- pagebreak -->

### Typed protocols and content identity

The native boundary defines explicit OpenAI Responses, Anthropic Messages and Qwen compatible chat routes. Configuration binds a protocol, model, endpoint, credential reference and limits. Unsupported capabilities fail before dispatch. The host mediated subscription path retains the inherited adapter validators. Codex-led native execution uses an explicit trusted callback whose host owns dispatch, permissions and route evidence; createNativeHostBridge's inherited request validation specializes in Claude subscription-led assignments.

Inputs and returned values are copied into immutable JSON structures and identified by SHA256 content hashes. Native results must match the exact request, run and agent identities. The Responses parser rejects contradictory nested completion states and malformed message envelopes, even when the outer response claims completion. These checks bind completed output to the authorised request and reject stale or ambiguous protocol results.

### Dependency scheduling and resource ownership

A directed acyclic graph expresses prerequisite relationships. Independent jobs may overlap; dependent jobs wait for successful prerequisite results. Failure or cancellation blocks descendants. Each admitted task binds its input and definition hashes, and dependency values are frozen before another task receives them.

A shared resource pool acquires a job's declared resources atomically. Canonical writer paths serialize aliases and overlapping directory scopes. Named model and CPU slots enforce configured capacities. An exclusive benchmark lease excludes all other participating work, including tasks without named resources. Queued writer aliases are revalidated before dispatch, and filesystem root writer scopes are refused.

These are cooperative leases within one controller process. Separate coordinator instances must share the same pool. The implementation does not provide cross process locks, a global machine scheduler or an operating system sandbox. External workload availability remains a host preflight responsibility.

### Budgets cancellation and effect boundaries

The executor reserves request and output token capacity synchronously before asynchronous transport begins. Concurrent calls cannot oversubscribe that route's configured reservation. Known usage reconciles the reservation; unknown usage retains it. There is no automatic retry, provider fallback, model loading or credential substitution. Token limits are not a monetary price guarantee.

Cancellation follows an explicit state machine and enters a draining state. Leases remain held until the callback settles; uncertain remote settlement also requires an explicit trusted acknowledgment. A timeout does not establish that remote inference stopped. The coordinator signals its task's cancellation token and accepts no PID to kill, protecting unrelated processes from mistaken ownership claims.

The evaluator uses rootless containers with no network, dropped capabilities, a read only root and bounded CPU, memory and PIDs. The disposable workspace is writable; oracle and tool mounts are read only. Physical probes verified those boundaries and absence of host credentials. Resource creation records intent before effects, then reconciles exact owned identities after process settlement. Uncertain cleanup drains; foreign resources survive.

<!-- pagebreak -->

## Experimental method and verified evidence

The whole program evaluator follows a clean build, correctness tests, warmup and repeated workload sequence. A compilation or test failure prevents benchmark admission. It records wall time, peak resident memory, build cost and configured artifact sizes. Compiler flags can participate in the genome, so build settings belong in the evidence alongside source and workload identities.

For small gains, the historical comparator alternates baseline and candidate execution, reversing order between pairs. This reduces sensitivity to running every baseline before every candidate. A bootstrap with random seed 42 resamples the measurements 4,000 times to estimate an interval for the ratio of median runtimes. It is empirical evidence for a defined workload, not a formal proof or a guarantee across machines.

### Historical comparison retained from the original engine

| Measurement | Recorded result |
| --- | --- |
| Workload | Compiled C sum of squares fixture |
| Sampling | 31 runs per arm with interleaved execution |
| Baseline median | 39.9431 milliseconds |
| Candidate median | 34.5176 milliseconds |
| Ratio of medians | 1.15718 times |
| 95 percent bootstrap interval | 1.13556 to 1.18149 times |
| Median peak memory | 11,180 KiB in both arms |

This comparison supports a workload specific historical improvement. Current ADDAX performance and general optimisation ability require their own evaluation. Comparisons using other baselines remain separate. The xxHash workflow established a real project baseline; an LLM generated improvement against it was not demonstrated.

### Qualification of the integrated engine

The accepted bundle passed 361 Node, 18 Python and 77 legacy tests with zero skips. Sequential physical probes exercised the frozen external C oracle across 4,097 input lengths, warmups, compiler search and 31 paired samples. Four distinct owned Python children demonstrably overlapped. Three loopback provider protocols exercised the complete workflow; they establish protocol behaviour rather than live model quality.

Regression evidence retains build and test failures, rejects zero-proposal success, blocks missing authentication before state creation, and preserves the source branch. Seven forged reserved metric keys are rejected so candidate stdout cannot replace runner time, memory, build or artifact observations. Complete runtime inventory checks reject native extension shadows before package imports. Creation timeout and cancellation probes preserve foreign resources and confirm owned cleanup.

Source, evaluator, oracle, patch and package hashes bind the experiment. Candidate scope guards and read only oracle/tools now protect the portable evaluation boundary. Independent holdouts remain further qualification, not a universal correctness proof. Packaging passed inventory and privacy checks; scratch plugin lifecycle checks qualify the inherited skills separately from the engine CLI.

<!-- pagebreak -->

## Engineering decisions and trade offs

The central design decision is to preserve the recovered optimisation algorithms while replacing their machine specific ports. A clean reusable package needs explicit provider, state, repository, worktree and sandbox interfaces. This preserves source ancestry and makes changes to integration behaviour reviewable.

Recovery identified and corrected two adapter drifts. The compiler tuner now supplies an actual sandbox identity to the evaluator. The xxHash manifest uses an immutable packaged tool reference instead of an unavailable absolute host wrapper path. Regression cases preserve both repairs without changing the recovered search algorithms.

| Decision | Engineering consequence |
| --- | --- |
| Preserve original algorithms | Compare deterministic behaviour against the recovered source before extending search policy |
| Separate generation from acceptance | Candidate scores cannot grant permissions or approve their own evidence |
| Retain unknown settlement | Resource reuse waits rather than assuming a timeout stopped remote work |
| Measure native hotspots first | C++ kernels need differential correctness and reproducible performance evidence |

Profiling tested whether a C++ rewrite was worthwhile. Five selected CPU replays at actual pilot inputs used 0.4013 seconds of Python CPU, including 0.3697 for bootstrap and 0.0187 for context packing; the reference synthetic workflow took 227.49 seconds overall. These are different observations, not additive partitions or a total Python CPU share. This workload did not justify a rewrite or a projected speedup.

Bounded parallelism aims to increase search capacity while preserving resource ownership and measurement independence. Search work may overlap under leases; benchmark work requires exclusion from competing participating jobs. Promotion remains serialized and lead reviewed. Durable recovery and cross process coordination require additional design and evidence.

## Contribution and technical leadership

My contribution is the project's direction and its acceptance discipline: whole program scope, measured objectives, preservation of working systems, explicit authority and a reusable engine architecture. These choices connect experimental search with practical delivery requirements. They also determine which attractive claims the project is prepared to make and which still need evidence.

Implementation and review were AI assisted. Codex provided lead orchestration and configured workers produced scoped changes. Independent review strengthened result identity, completion and writer admission, then closed metric forgery, interrupted creation and import inventory defects before core acceptance. Earlier local ADDZGPT work contributed generated candidates and a recorded advisory review; its contribution is distinct from new executor qualification.

Claude CLI authentication remained unavailable at core qualification; no consultation or fallback is credited. The three-protocol workflow used local fixtures, while live portfolio qualification is ongoing. New paid model spend for this phase was £0, with no model or production configuration changes. Local inference consumes machine resources; zero new spending does not mean computation has no cost.

<!-- pagebreak -->

## Product maturity and next qualification gates

The accepted core now joins the recovered genetic operations, materialized parent edits, archive, dependency packing and statistical comparison to portable runtime interfaces. Seeded reference fixtures, retained historical A/B replay and actual rootless execution establish a reviewable baseline for further innovation.

Users retain the complete first party checkout or archive to run the qualified CLI/API with explicit source, evaluator, sandbox and provider plans. Installing the inherited Codex skills alone does not install or activate the engine. The controller cannot automatically accept or promote a candidate; the tested workflow records zero accepted candidates until a separate lead decision.

Each live route still needs a bounded canary recording requested and observed model, finish state, usage availability, cancellation outcome and permissions. Larger repositories and independent holdouts must establish quality and generality before new search policies or native kernels are justified. Context capacity alone does not demonstrate useful full-window behaviour. Commercial parity requires dated, comparable paid service evidence and remains unproven.

Upstream intake uses explicit source identities and isolated worktrees. The inspection helper reports local ancestry without an implicit network fetch; an explicit fetch updates the tracking ref without merging custom work. Reviewed scope, licence checks, regression evidence and independent acceptance precede integration. Public packaging must retain inherited attribution, exclude private runtime material and bind shipped files to the reviewed inventory.

## Acknowledgements and research foundations

Ethan Rogers' **Codex on Crack** inspired and provides the development foundation for ADDAX. Its planning, delegation, worktree and review approach is inherited work, and its MIT licence and attribution are retained. Andrew Addison's project direction and the evolving ADDAX implementation should be read with that foundation clearly acknowledged. [1]

Sakana AI's Darwin Gödel Machine research provides context for empirical exploration through archives of evaluated descendants. That connection informed the recovered project's direction; ADDAX has not demonstrated the complete self rewriting agent described in that research. Google DeepMind's AlphaEvolve connects model proposed algorithms with automated evaluation. OpenEvolve's release history supplies further engineering reference points for traceability and evolutionary workflows. [2–4]

### Primary references

- [1 Codex on Crack original project](https://github.com/ethanplusai/codex-on-crack)
- [2 Sakana AI Darwin Gödel Machine](https://sakana.ai/dgm/)
- [3 Google DeepMind AlphaEvolve](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/)
- [4 OpenEvolve release history](https://github.com/algorithmicsuperintelligence/openevolve/releases)

Optional support is available through [GitHub Sponsors](https://github.com/sponsors/addisand). Support does not alter the evidence required for release or promise future performance.
