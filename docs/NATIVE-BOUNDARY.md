# Native provider and control foundation

The Node provider/control modules are exercised with synthetic local HTTP servers
and bounded owned child processes. The recovered [composite optimizer](../engine/README.md)
now uses them through a native Python process bridge and opt-in project CLI.
`admitEngine()` accepts only the pinned lineage, complete port inventory and
reviewed Node boundary; missing or altered provenance fails closed.

The roadmap describes the complete product direction. Original-algorithm
conformance and a real sandboxed C workflow have separate engine checks. Live
provider quality, representative optimization gains and cross-process controller
coordination are not established by these fixtures. No credentials, paid calls,
model loads or service changes are needed for the tests.

`createNativeHostBridge` currently specializes in inherited Claude subscription-led assignment validation; Codex-led OpenAI host execution can use the explicit trusted `ExecutorRegistry` callback seam, with dispatch, permissions and observed-route evidence supplied by the host.

## Executor interface

`scripts/native/executors.mjs` exports `ExecutorRegistry(routes, {env, bridges})`,
with `doctor(id)` and `execute(id, input, {signal})`. Route configuration is a
strict object with `id`, `kind`, exact `model`, and mandatory `limits`:
`requests`, `maxOutputTokens`, `totalOutputTokens`, `maxInputBytes`,
`maxResponseBytes`, `timeoutMs`. All limits are positive bounded integers.

HTTP kinds are `openai-responses`, `anthropic-messages` and `qwen-chat`. Each
requires an explicit `baseUrl` and a credential **environment variable name** in
`credentialEnv`. There are no default endpoints, models or fallback environment
names. Different configured routes cannot share a credential reference. Only
the named values are retained and forwarded; unrelated environment values are
not copied. HTTPS is required except for loopback HTTP. An explicitly configured
loopback Qwen route may use `credentialEnv: null` without an Authorization header.
The Anthropic route requires an explicit dated `apiVersion`; effort is optional
only where the adapter defines its wire representation.

Input contains text `messages` (`system`, `user`, `assistant`) and optionally an
`outputSchema`. This boundary does not execute tool calls. Responses and Messages
support a narrow locally validated JSON-schema subset: object/array/scalar types
and enums, with all object properties required and no additional properties.
Unsupported schema keywords are rejected before dispatch. Qwen chat is currently
text-only; requesting schema constraints fails rather than assuming a server's
extension support. Anthropic system instructions must occur once at the start.

Request reservations happen synchronously before transport, so concurrent calls
cannot oversubscribe a route's request/output-token budget. Known output usage
reconciles the reservation; absent/invalid usage consumes the full reservation.
Failed/uncertain remote work is not automatically refunded. Provider-enforced
token limits are not a monetary guarantee; provider pricing and paid access need
their own explicit authorization. There is no retry or provider fallback.

Results distinguish completion, refusal, incomplete output, unsupported tools,
model mismatch, authentication/API errors, parse/size failures, cancellation and
timeout. An exact model mismatch never returns completed text. HTTP redirects are
not followed with credentials. Bodies are byte-bounded and non-streaming;
timeouts/cancellation abort the local request but can leave remote inference
running, so the result reports `draining: true` when settlement is unknown.

The private result can contain completed text/parsed values. Its separate
`evidence` contains hashes, route kind/model, elapsed time, normalized usage and
budget counters; it omits prompts, outputs, endpoint strings, credential values
and server error bodies. API model identity is provider-response reported; bridge
identity is explicitly host-reported. Neither a fixture nor a callback claim
establishes a real-client route. Missing usage remains unknown.

## Explicit host mediation

`scripts/native/bridges.mjs` supplies factories for trusted host callbacks.
`createNativeHostBridge` reuses the existing scoped lead-request, host-action and
worker-result validators. It binds the exact input hash and canonical workspace,
requires explicit request budget authorization, and passes an unexecuted
`native_worker_dispatch` envelope to the host. It never spawns another coding CLI.
Returned request, run and agent IDs must all match exactly; omitted or stale
identities fail even where the inherited worker validator permits them.

`createSubscriptionBridge` reuses unchanged Claude adapter model/tool/safe-mode
validation. Its unexecuted envelope asks the host to use the existing strict
subscription adapter; the host still owns authentication, workspace/tool grants,
actual invocation and client evidence. The fixed existing Claude model constant
is unchanged. The registry accepts neither command/environment configuration nor
automatic API fallback for host routes. A missing injected callback fails closed.

Callbacks must settle only once their owned work is quiescent, or report
`draining: true`. They must not convert request/model declarations into claims of
observed provider use. This bundle called no real provider; Claude subscription
authentication was unavailable during lead checks, not consulted through a
substitute route.

## Runtime coordinator

`scripts/native/coordinator.mjs` exports `ResourcePool` and `Coordinator`.
Tasks declare a unique ID, dependency IDs, immutable JSON input and matching
SHA-256 `inputHash`, a trusted `run` callback, `writes`, optional worktree,
resource counts, `benchmark` and bounded `timeoutMs`. Constructor validation
rejects cycles, missing dependencies and changed inputs before execution.

`start()` returns `done`, `snapshot`, `cancel`, `drainToken` and `confirmDrained`.
Accepted dependency results are frozen and hash-bound. Children wait for success;
failed/cancelled parents block descendants. Promotion/integration is not part of
this module and remains lead-reviewed. Hashes bind inputs/definitions/results;
callers must include source/evaluator/toolchain identities in those inputs when
performing real evaluations. Event records are in memory, not a durable
crash-resume journal.

A pool acquires every resource for a task atomically. Canonical worktree writer
paths, including aliases/ancestor overlaps, serialize. Named model/CPU/etc. slots
enforce configured counts. A benchmark lease excludes every other participating
job, even jobs without named resources. Separate coordinators must share the
same pool. Ownership tokens prevent a failed job from releasing another owner's
leases. Cancellation signals only the task's AbortSignal; the coordinator accepts
no PID and never kills a foreign process.
Filesystem-root writers are rejected. Queued writer paths are revalidated against
their admitted canonical identity immediately before dispatch; replaced aliases
fail rather than acquiring stale writer authority.

Timeout/cancel enters draining. Leases remain held until the trusted callback
settles. If it reports unknown settlement, an explicit acknowledgment with that
task's drain token is also required; acknowledgment cannot release an unsettled
callback. A stuck callback therefore stays visibly draining rather than allowing
a replacement writer to race it. There is no automatic stale-lease theft.

These are cooperative leases inside **one controller process**, including its
owned child jobs. They are not filesystem locks across independent controller
processes and do not inspect or preempt external production/benchmark workloads.
A caller must preflight route/auth/budget and external workload availability
before preparing worktrees or launching real work. There is no security sandbox,
global machine scheduler, durable lease recovery or automatic model loading.

## Experiment state identity

Experiment state is bound to the complete port inventory. This publication normalizes
the benchmark wrapper's final newline and therefore has a new byte identity; use a
fresh private state directory. Existing experiment archives and locks are neither
migrated nor cleared. The original qualification evidence retains its original hashes.

## Source contracts and verification

Wire contracts were checked against official documentation on 28 November 2026:
[OpenAI Responses structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses),
[Anthropic Messages](https://platform.claude.com/docs/en/api/messages), and
[Qwen vLLM OpenAI-compatible chat](https://qwen.readthedocs.io/en/latest/deployment/vllm.html).
Provider/model-specific support still needs an authorized real-client canary
before release claims. No provider SDK dependency is introduced.

```sh
node --test tests/native-executors.test.mjs tests/native-bridges.test.mjs tests/native-coordinator.test.mjs
```

Tests cover actual loopback transport, protocol parsing, isolated auth, redaction,
refusal/incomplete output, budget races, timeout/cancellation, host mediation and
owned resource release. Child-process timing demonstrates actual disjoint overlap;
overlapping writers and model slots serialize, benchmarks exclude competing jobs,
failed dependencies block children, hashes remain immutable and a foreign child
survives cancellation. Existing script/doc/test source trees select these files
for distribution; explicit selector regression checks guard their inclusion.

## Native context admission

The full-distribution project API accepts optional `contextBudgetChars` (default `800000`, integer `1..800000`). It is host-owned configuration, serialized with source/seed requirements and bound into private state; providers cannot change it. Doctor computes bounded credential-free baseline coverage metadata but independent auth/sandbox/source gates still apply, and no worktree/state/provider action occurs. Runtime admission checks exact full required source/seed/resolved-local content after parent materialization and immediately before asks/retries. Original packer behavior remains unchanged where admission succeeds.

Direct-source crossover is not silently converted into another prompt algorithm: it rejects missing required multi-file content and applies the budget to aggregate parent/base source context. Context characters, joined UTF8, framed/wire bytes and measured tokens have different scopes. See [engine documentation](../engine/README.md) for static graph, invalid-encoding, source-race and fresh-state limits. Historical qualification is dated evidence and is not rerun or relabelled by this feature.
