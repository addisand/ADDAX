# ADDAX engineering case study

*Engineering AI assisted optimisation through evidence and control*

Andrew Addison | 29 November 2026

## Executive perspective

ADDAX combines empirical software optimisation with controlled AI assisted engineering. It integrates Andrew Addison's evolutionary optimisation system with a development workflow founded on Ethan Rogers' Codex on Crack. Candidate generation, measurement, execution authority and acceptance are explicit and testable.

I set the project direction, architecture priorities and acceptance requirements. The objective is to explore source, dependency and compiler improvements with evidence of each change. AI workers assist implementation and review; I retain decisions about scope, access, cost and release.

Core qualification on 28 November covered the reusable first party package, CLI and API: 361 Node, 18 Python and 77 legacy tests passed with no skips. An isolated C workflow exercised generation, correctness, crossover and paired measurement. On 29 November, a corrected timing boundary demonstrated an improvement in one archived C fixture. Both real project baselines then qualified. A source complete cJSON request produced a candidate that passed pinned tests; independent criticism flagged a possible ownership compatibility difference. Its hidden workload measured about 0.66 percent less elapsed time, below the declared acceptance threshold. The candidate was not promoted. Full live provider qualification remains ongoing.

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

The native boundary defines explicit OpenAI Responses, Anthropic Messages and Qwen compatible chat routes. Configuration binds a protocol, model, endpoint, credential reference and limits. Unsupported capabilities fail before dispatch. Trusted host callbacks also support native execution. The inherited specialised subscription bridge requires Claude lead metadata; the separately qualified OpenAI native host component uses the generic callback seam without inventing Claude identity or weakening its validator.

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

## Measurement validation and current reassessment

### Independent observation before performance claims

Controlled exit timing exposed a defect in the original runner. Python's POSIX timed process wait uses polling, which could add tens of milliseconds to a short measurement. The original records remain unchanged; their earlier lack of a clear gain does not establish equivalence between implementations. [5]

The correction uses Linux process file descriptors to observe exit events, with monotonic deadlines and an explicit single threaded worker requirement. Signal masking protects process reaping and status registration from cancellation races. Unsupported capability or uncertain cleanup fails closed. This changes the runtime boundary and its inventory identity, while preserving the recovered search algorithms.

Thirty controlled samples across ten doses compared the corrected runner with an independent observer. The largest absolute discrepancy was 0.2053 milliseconds. Seven physical lifecycle controls also passed, including timeout, cancellation and preservation of an unrelated sibling process. Three samples per dose do not establish tail latency or hard real time guarantees.

### Reassessment with the identical archived candidate

| Measurement | Corrected meter result on 29 November |
| --- | --- |
| Workload | One archived synthetic C sum fixture with identical fixed work |
| Sampling | 31 alternating pairs with all 62 measurements retained |
| Baseline median | 99.9410 milliseconds |
| Candidate median | 76.8773 milliseconds |
| Ratio of medians | 1.3000 times or 23.08 percent less elapsed time |
| Original bootstrap interval | 1.2905 to 1.3202 times at 95 percent |
| Paired sensitivity interval | 1.2919 to 1.3179 times at 95 percent |
| Median peak memory | 8,812 to 8,828 KiB with no memory improvement |

Independent review reproduced the sample mapping, alternating order and both intervals. Source, patch, compiler settings, oracle and work count matched the archived case; fresh archive identities prevented incompatible measurements sharing state. Correctness passed and all required binaries were present and nonempty. No model request was needed. All owned work settled, the source remained clean and the model service was unchanged.

This is a whole child elapsed time result for one synthetic case on one host and toolchain. It is separate from the earlier sum of squares comparison and does not establish representative project gains, unseen input performance or commercial parity. No candidate was automatically promoted.

<!-- pagebreak -->

## Representative workload qualification

### Baseline calibration before candidate selection

Two real C projects exercise seeded large buffer hashing in xxHash and parsing, traversal and deletion in cJSON. Source, toolchain, correctness contracts and work counts are frozen before candidate generation.

xxHash uses an official upstream revision plus an identified local manifest commit. cJSON uses official version 1.7.19; neither pin is a latest release claim. Identical fixed GCC settings isolate source changes from compiler tuning.

Calibration selects the first count crossing 1.5 seconds, then checks seven baseline repeats and three runs at twice the count. Predeclared gates require a median of one to three seconds, relative median absolute deviation at most one percent, maximum absolute deviation at most three percent, and a dose response of 1.9 to 2.1. All samples remain. These qualify local measurement stability, not commercial performance.

| Qualified measure | xxHash / cJSON |
| --- | --- |
| Frozen work count | 32,768 hash calls / 4,096 workload iterations |
| Baseline median elapsed | 2.1348 seconds / 2.2945 seconds |
| Relative median absolute deviation | 0.505 percent / 0.079 percent |
| Maximum absolute deviation | 1.244 percent / 0.144 percent |
| Twice count response | 1.9759 times / 2.0186 times |

These baseline results show no candidate improvement. Fresh state and evaluator identities bind subsequent comparisons to the fixed counts.

### Differential correctness and workload integrity

The hash workload cycles sixteen deterministic one mebibyte buffers. A separate translation unit and disabled link time optimisation prevent the caller using a pure function annotation to hoist repeated hash calls. Volatile invocation counters and symbol evidence establish actual calls across the trusted boundary; they are not counts of CPU instructions. Differential outputs cover seeds, lengths and alignments, with same address mutations checking stale results.

The JSON workload checks twenty eight semantic documents against Python JSON outputs and runs eighteen upstream core suites, retaining one numeric test ignore from the original harness. A specific malformed Unicode escape is accepted as an empty C string with complete input consumption; six structural malformed cases require rejection. This preserves pinned compatibility. The original overstrict contract failed before cJSON benchmark calibration; its raw failure remains separate from the revised contract and successful calibration.

Trusted drivers, independent oracles and nonempty build artifacts precede timing. Negative controls for incorrect results, missing work and cached output fail. Candidate output cannot supply authoritative time or memory. Raw C outputs preserve full integer precision; some earlier JavaScript result fields rounded large unsigned checksums. Internal correctness checks remain authoritative.

<!-- pagebreak -->

## Representative generation trials and input cost

### A bounded large context cohort

The first live cohort explicitly requested a 350,000 character repository context budget and a 300 second generation stage for each project. Both fresh baselines passed their build and correctness gates. Each project then forwarded exactly one request to the existing resident local route. Neither returned a complete candidate within that stage, so neither reached critique or paired comparison. No automatic retry or candidate promotion occurred.

| Generation trial measure | xxHash / cJSON |
| --- | --- |
| Forwarded request bytes | 362,413 / 373,941 |
| Forwarded requests | One / one |
| Complete candidates | Zero / zero |
| Native host critiques dispatched | Zero / zero |
| Search and final comparison pairs | Zero / zero |
| Controller work elapsed | 331.993 seconds / 342.969 seconds |

The elapsed figures include controller preparation and baseline evaluation as well as the generation stage. They are not inference throughput or candidate runtime measurements. The completed source archive, earlier synthetic gains and qualified baseline medians remain separate evidence.

### Observing the input processing boundary

A read only cJSON service observation at 12:04:51 UTC reported 91,136 prompt tokens processed, zero decoded tokens and 4,096 output tokens remaining. Its request had been forwarded at 12:00:02 UTC. This directly identifies substantial input processing before any generated token at that sample. It does not establish the final token count, model quality or a general latency distribution.

The route was bound to the existing listener identity, reported model filename and actual 524,288 context configuration. Complete response model and usage fields remained unavailable. Unknown usage retained the full configured output reservation. OpenAI assisted implementation and review; this cohort dispatched no OpenAI project critic because candidate validation was never reached. Live Claude remained explicitly deferred.

Owned containers and evaluation worktrees were cleaned up, and both source checkouts remained clean at their pinned revisions. Subsequent observations confirmed the same resident service idle again. Original draining results remain unchanged, with later quiescence recorded separately. These trials supply no candidate quality score or optimization effect.

The next input policy must fit both useful source coverage and local request latency. Required production functions, dependencies and exact edit blocks must remain visible; correctness and held out measurement continue to govern any resulting proposal.

<!-- pagebreak -->

## Source complete input budgeting

### Dependency coverage before prompt reduction

Offline analysis reproduced both large context requests with the original packer. The native CLI passes no explicit context budget, so the unchanged generator and packer inherit an 800,000 character default. The manual trial deliberately used 350,000 characters. These are character budgets, separate from framed request bytes and measured tokens.

The packer admits whole files in priority order. At 12,000, 32,000 or 48,000 characters it can skip a large production implementation and include smaller headers, build files or tests instead. Function names appearing in those files do not supply the missing implementation. A smaller prompt therefore needs a coverage check as well as a size limit.

The complete declared seed and resolved local dependency files need selected file budgets of 279,655 characters for xxHash and 96,847 for cJSON. The latter selects exactly cJSON.c and cJSON.h. Their whole file contents and hashes match the pinned source, with no optional preferred files selected. The joined context is 96,848 characters because the original packer adds a separator.

### A separate cJSON budget experiment

Using the original protocol, goal and dependency graph, an offline reconstruction produced a 98,120 character framed prompt and a 101,998 byte request. That preview retained the old baseline UUID solely to verify reconstruction. A fresh experiment must bind its own baseline identity and request hash before dispatch.

| Declared input control | Separate cJSON experiment |
| --- | --- |
| Existing packer budget | 96,847 characters |
| Required source coverage | Complete cJSON.c and cJSON.h with matching hashes |
| Forwarding limit | 120 KiB for the actual request |
| Original optimizer algorithms | Retained without modification |
| Correctness and workload | Same pinned contract and 4,096 workload iterations |
| Final evidence | Independent hidden workload, with no post reveal edits |

The reduced request is about 73 percent smaller in bytes. This measures input size, not latency or optimisation gain. An initial attempt passed its baseline but stopped before forwarding because the witness assumed a different nested JSON key order from the executor. Decoded prompt and body matched. That failure remains separate, with no model result credited.

The corrected experiment bound the expected bytes through the unchanged executor's canonical input snapshot. The complete source and strict actual byte checks remained mandatory. Its live generation and subsequent qualification are recorded separately below.

### Reviewed innovation priorities

Expose explicit CLI budgeting and source coverage. Investigate bounded edit context, proposal diversity and duplicate detection. Supported [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) access needs separate consent, permissions, usage and cancellation qualification under official [preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). These are roadmap priorities; no new provider route is enabled.

## Live source complete candidate and qualification

### A completed local proposal

One cJSON request completed with a stop finish reason. Its response reported the configured local alias, 26,457 prompt tokens, 1,434 completion tokens and 42 cached prompt tokens. Provider elapsed time was 114.342 seconds. This nonstreaming exchange supplies no first visible token measurement or sustained generation rate.

The patch passed twenty eight semantic documents, 80,877 checked nodes, six structural rejection cases, the retained Unicode compatibility case and eighteen upstream core suites. Nineteen required artifacts were present. Source, patch, evaluator and artifact hashes were frozen. These checks establish neither universal correctness nor a speedup.

### Review transport and continuation

The first critic callback stopped because its reader denied the SSD review path. No actor was dispatched in that attempt. Its failure remains separate; owned CPU resources settled and the model remained unchanged.

A continuation imported and revalidated the identical patch in fresh state. One native OpenAI actor, observed as gpt-6.1-sol with high reasoning effort, read three ordered workspace chunks and rated it weak at 5.5 out of 10. Caching the reference flag across recursive deletion may change ownership behaviour if a custom deallocation hook alters the still live parent's metadata.

An audit initially rejected two client bootstrap records. A reviewed offline projection admitted only those pinned records and retained the complete action audit. Original log, projected view and failure remain distinct. The encrypted handoff was not independently decoded; lead dispatch records supply authority. Acceptance covers critique provenance, without resolving compatibility or approving the candidate.

### Fixed comparisons and acceptance outcome

A measurement run imported the same patch into fresh state, with no new AI work. Both fixed comparisons completed; all 124 timed samples remain. Hidden workload disclosure followed candidate freezing and accepted critique evidence. No candidate edit followed disclosure.

| Measurement | Search workload / hidden final workload |
| --- | --- |
| Pairs per comparison | 31 / 31 |
| Baseline median seconds | 2.294664 / 2.230501 |
| Candidate median seconds | 2.281574 / 2.215835 |
| Ratio of median runtimes | 1.005737 / 1.006619 |
| Paired 97.5 percent interval | 1.004227 to 1.007843 / 1.004118 to 1.008730 |
| Median peak memory KiB | 8,808 to 8,808 / 8,816 to 8,808 |

Hidden elapsed time fell about 0.66 percent. The original independent arm 95 percent interval is 1.004282 to 1.008463 times. Both order groups favour the candidate, but both comparisons fail the declared paired lower bound gate of 1.01. Eight KiB establishes no material memory improvement. Compatibility remains unresolved and no candidate was promoted. The timing difference supports no general optimisation or commercial parity claim.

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

My contribution is the project's direction and acceptance discipline: whole program scope, measured objectives, preservation of working systems, explicit authority and a reusable engine architecture. These choices connect experimental search with delivery requirements and determine which claims the evidence supports.

Implementation and review were AI assisted. Codex provided lead orchestration and configured workers produced scoped changes. Independent review strengthened result identity and admission, then closed metric forgery, interrupted creation and import inventory defects. Earlier local ADDZGPT work contributed generated candidates and an advisory review, separately from new executor qualification.

Live Claude verification remains deferred by the owner; no consultation or fallback is credited. Local ADDZGPT execution and an OpenAI host reported native critique component have actual evidence, distinct from the three local protocol fixtures. These do not qualify every provider path. New paid model spend was £0; local inference still consumes machine resources.

<!-- pagebreak -->

## Product maturity and next qualification gates

Run the CLI/API from the complete first party checkout or archive with explicit source, evaluator, sandbox and provider plans. Inherited Codex skills alone do not activate the engine. Acceptance and promotion require a separate lead decision.

Live route qualification records requested and observed model, finish state, usage, cancellation and permissions. Larger repositories and independent holdouts must establish generality. Context capacity alone does not establish full-window usefulness. Commercial parity needs dated, comparable paid service evidence and remains unproven.

xxHash and cJSON baselines are qualified. Their first generation attempts timed out. A reduced cJSON request produced a candidate that passed pinned tests and received independent criticism. Its 31 search pairs and 31 hidden final pairs completed without new AI work. The small timing difference fell below the practical gate, and the compatibility concern remains unresolved. No candidate was promoted. Paired and order sensitivity and the predeclared two endpoint policy govern interpretation; all samples remain, with no candidate edit after holdout disclosure. Broader project gains remain unproven.

The corrected runner was published as a separate 29 November preview. An independent download verified all 276 public source files against the accepted inventory. The original tag, measurements and failures remain preserved. New runner identities require fresh state.

Upstream intake binds source identities and isolated worktrees. Inspection reports local ancestry; an explicit fetch updates tracking without merging custom work. Scope, licence and regression review precede acceptance. Public packages retain attribution, exclude private runtime material and verify shipped files against their inventory.

## Acknowledgements and research foundations

Ethan Rogers' **Codex on Crack** inspired and provides ADDAX's development foundation. Its planning, delegation, worktree and review approach is inherited work. Its MIT licence and attribution remain, alongside the separate record of Andrew Addison's contribution. [1]

Sakana AI's Darwin Gödel Machine informed exploration through archives of evaluated descendants; ADDAX has not demonstrated its complete self rewriting agent. Google DeepMind's AlphaEvolve connects model proposed algorithms with automated evaluation. OpenEvolve provides further engineering references for traceability and evolutionary workflows. [2–4]

### Primary references

- [1 Codex on Crack original project](https://github.com/ethanplusai/codex-on-crack)
- [2 Sakana AI Darwin Gödel Machine](https://sakana.ai/dgm/)
- [3 Google DeepMind AlphaEvolve](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/)
- [4 OpenEvolve release history](https://github.com/algorithmicsuperintelligence/openevolve/releases)
- [5 Python process wait documentation](https://docs.python.org/3.12/library/subprocess.html#subprocess.Popen.wait)

Optional support is available through [GitHub Sponsors](https://github.com/sponsors/addisand). Support does not alter the evidence required for release or promise future performance.
