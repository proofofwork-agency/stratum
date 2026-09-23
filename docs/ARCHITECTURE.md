# Stratum: evidence and execution outside the prompt

Status (2026-09-23): installable standalone runtime with a locally verified
Docker oracle CLI for JSON-callable Python functions. General savings and
competitive superiority remain unproven. The separate 48-run `gpt-6-sol` study
is complete; no experimental edit default passed its promotion gate.

Read [the README](../README.md) for setup and the short explanation, the
[roadmap](ROADMAP.md) for priorities and acceptance gates, and the
[coding guide](CODING_HARNESS.md) for execution and recovery details. This document
describes boundaries and mechanisms; the roadmap distinguishes shipped behavior
from experiments and planned work.

## Current status and immediate work

| Surface | Current state | Decision |
|---|---|---|
| Coding edit contract | Exact substring replacement is the default; strict unified hunks are opt-in | Compare completed tasks, not response length |
| Failure locations | `failure_context` / `--failure-context` is implemented, off by default | Compare on/off inside each edit-format arm; record whether usable hints actually occurred |
| Model context | Fresh self-contained compilation per call; no raw transcript replay | Preserve this boundary; do not add a lossy summary or a cross-turn “already seen” shortcut |
| Live experiment | Twelve frozen authored tasks, Python + TypeScript; ten multi-file, two short controls, two legacy-code distractor cases | Forty-eight completed Sol runs with complete receipts; no model mixing with incomplete V2 |
| Experiment transport | Local OpenCode `codex-delegator` library, authenticated Codex app-server on the existing ChatGPT plan | A fresh ephemeral thread per packet; no silent fallback or model switch; not direct HTTP or billed dollars |
| Verification | Supported `stratum fix`/`code` CLI requires external parent-owned catalog and Docker oracle for JSON-callable Python functions; experimental Python API still accepts operator argv | Candidate executes in a read-only restricted container, while expectations and JUnit remain in the host parent. Arbitrary operator API verifiers have no adversarial guarantee |
| Host plugins | Pi/Oh My Pi research/expand tools and MCP | They do not replace, compact or clear host history |
| Product readiness | Six local suites and six clean wheel smokes on macOS/Linux × Python 3.11/3.12/3.14 | Local standalone gate passes for the documented function scope; hosted CI and registry publication remain separate |

**Study state:** the prior Astra V2 study is retained at 36/48 with its
[interim audit](audits/2026-09-22-v2-interim-audit.json). The user then required
no further Astra calls. A new Sol study was frozen and completed at 48/48; its
[final audit](audits/2026-09-23-factorial-sol-final.json) passed before measured
source was changed. See [TASKS.md](TASKS.md) for the result and limits.

Experiment implementation: [runner](../evals/factorial.py),
[fixtures](../evals/factorial_cases.py), [external grader](../evals/factorial_grader.py),
[delegate adapter](../evals/delegate_adapter.ts). Local run artifacts are
`.stratum/factorial-live-v3-sol/{protocol,preflight,results}.json` plus each run's
requests, responses and candidate receipts. The frozen protocol is authoritative
for this experiment. `results.json` reports whether all runs are complete; a
partial aggregate is not a winner. The completed Sol protocol/results/audit are
copied to `docs/audits/`; this authored task set is not an independent benchmark.

The initial `factorial-live-v1` was stopped because the evaluation bridge treated
the delegate library's `userMessage` lifecycle events as tool execution. Its failed
runs, raw answers and usage are retained separately. V2 fixes that event filter,
with a regression test, without revising the task text or acceptance cases.
Do not pool V1, V2 or Sol V3 as the same treatment or erase setup cost.

## Target and scope

The problem applies to coding, document research, support, data analysis and
multi-agent automation. Filesystem work is a particularly observable test case.
The unit of optimization is **cost per correctly completed task**, including
retrieval, indexing, classification, reasoning, verification and recovery.

Stratum separates durable application state from a model's temporary input.
Models request evidence or propose changes. Local software owns search execution,
resource discovery, state persistence, scheduling, validation and accounting.

## Requirements from the user

1. Research repeated context, forgetting, pollution, unnecessary tool round trips
   and cheap routing using current primary sources and the supplied repositories.
2. Use Pi, Oh My Pi and DeepSeek Harness as source-level reference implementations.
3. Study Umwelt, Reporecall, ContextRelay and ThinkTank without assuming their
   research claims are proven or reviving parked experiments.
4. Preserve the useful properties of refinery, PFS and Borderly batch workflows:
   dependencies, independent role contexts, executable gates, bounded repairs,
   resumability, and verification tied to the version actually tested.
5. Implement a provider-independent runtime, with measured retrieval and context
   behavior, and an integration path into real agent workflows.
6. Validate end-to-end quality and cost before declaring the objective achieved.

## Architecture

```mermaid
flowchart TD
    S[Files / documents / tool results / external records] --> I[Local ingestion and versioning]
    I --> E[Evidence store: immutable content + current source versions]
    U[Objective and acceptance criteria] --> W[Durable workflow scheduler]
    W --> Q[Local query plan: search, filter, join, inspect]
    E --> Q
    Q --> C[Context compiler: relevant evidence + task state + budget]
    C --> M[Model: propose / reason / request missing evidence]
    M --> V[Local validation and execution]
    V --> E
    V --> W
    W --> R[Result with verification and usage receipts]
```

### Implementation map

| Responsibility | Current implementation | Boundary |
|---|---|---|
| Entry points and integrations | [cli.py](../stratum/cli.py), [Pi](../integrations/pi.ts), [Oh My Pi](../integrations/omp.ts), [bridge](../integrations/bridge.mjs) | Native plugins add retrieval tools; they do not own host history |
| Evidence and retrieval | [store.py](../stratum/store.py), [semantic.py](../stratum/semantic.py), [dependencies.py](../stratum/dependencies.py) | Local scopes, versioned text, optional embeddings and static Python import hints |
| Request construction | [compiler.py](../stratum/compiler.py), [witness.py](../stratum/witness.py) | Whole-owned-request budget; optional source excerpts are off by default |
| Research state machine | [session.py](../stratum/session.py) | Structured actions and retained findings; answers are not verified outcomes |
| Coding and verification | [coding.py](../stratum/coding.py), [patches.py](../stratum/patches.py), [signals.py](../stratum/signals.py), [locations.py](../stratum/locations.py), [Docker oracle](../stratum/oracle/docker_verify.py), [oracle fix entry point](../stratum/oracle/fix.py) | Candidate edits and explicit application; supported CLI requires the parent-owned oracle/container boundary for JSON-callable Python functions only |
| Local orchestration | [workflow.py](../stratum/workflow.py), [lease.py](../stratum/lease.py) | Serial trusted stages and a single-host lease, not an OS sandbox |
| Inference and accounting | [model.py](../stratum/model.py), [codex_adapter.py](../stratum/codex_adapter.py), [accounting.py](../stratum/accounting.py) | Explicit transports; owned context and reported usage are separate metrics |
| Experimental ID encoding | [compact.py](../stratum/compact.py) | Working-tree opt-in; validation and efficiency gates remain open |
| Four-arm outcome evaluation | [factorial.py](../evals/factorial.py), [factorial_grader.py](../evals/factorial_grader.py), [delegate_adapter.ts](../evals/delegate_adapter.ts) | Evaluation-only transport bridge; no runtime default change or claim of native OpenCode-agent superiority |

### What crosses the model boundary

The request contains the objective, constraints, selected source content, bounded
task state and the response protocol. Raw history, full logs, source inventory
and the durable journal remain local unless selected into that request. Selected
content leaves the machine when the configured model runs remotely.

The response is a proposal. The local runtime, not the model, checks reference
membership, freshness, scope and edit preconditions. Test execution supplies
receipts. A separately invoked application step changes the original source tree.
Keeping that distinction is essential: neither a citation nor a model-authored
"passed" message substitutes for executed verification.

### Evidence store

Each source has a scope, locator, content digest and observation time. Immutable
blobs retain originals; mutable source heads indicate which version is current.
Chunks reference original line ranges. Copies do not require repeated content
storage. Citations must be revalidated against current source bytes before use.
Deletion invalidates dependent decisions. A successful search does not establish
completeness; unsupported files, exclusions and unavailable sources are explicit.

For external data the adapter must supply revision, freshness policy and access
scope. An ingested web/API/document snapshot is not a live remote freshness check.
Cross-user content deduplication must never cross authorization boundaries.

Retained values are classified separately from their claims. A value matching
complete contiguous source lines receives `current_source_excerpt` and a source
location; an exact complete structural projection receives
`current_structured_projection`. Neither grade verifies semantic truth, the
model's chosen label, or whether omitted neighboring text changes interpretation.
Paraphrases and partial-line matches retain the unverified-claim grade. Matching
uses the compiler's newline normalization and still requires scoped, fresh
sources. Optional witness excerpts do not duplicate a value already classified
as source data. Initial reference resolution is memoized only within one decision
compilation; final source revalidation is unchanged.

### Local evidence operations

The public operation is `research(question, sources, budget)`, not a requirement
to ask the model to orchestrate individual find/grep/read calls. Search and reads
are local operations; the result contains evidence, citations, omission counts
and retrieval diagnostics. `expand(reference)` obtains exact additional source.
No-match is an uncertainty result, not evidence that a concept does not exist.

Retrieval uses SQLite FTS and extractive line windows. Oversized JSON may also
produce typed leaf projections with field-path locators; they are explicitly not
verbatim source lines. An optional local embedding backend combines candidates
using reciprocal-rank fusion. It fingerprints actual model/tokenizer artifacts,
retains scope boundaries and reports missing/stale embedding coverage. Query
vectors are cached. Embeddings are candidate retrieval, not verified facts.
Python AST symbol metadata improves ranking; bounded scoped Python import hints
can retrieve dependency definitions in one or two hops. These are static hints,
not verified runtime resolution. Multi-language semantic references need maintained
parsers or LSP integration; regex matches must not be called a verified call graph.
Reporecall is a candidate retrieval backend; Umwelt is a candidate observation
backend. A narrow interface avoids copying their full implementations here.

### Context compiler

Every model step receives a newly compiled request: stable instructions, immutable
objective/acceptance criteria, relevant task decisions, bounded fresh evidence and
the output schema. Raw activity history stays outside the request. Required
instructions and objective cannot silently disappear to satisfy a token budget.
The compiler fails with an explicit budget error when required input cannot fit.

Overlapping index chunks do not justify returning the same source lines twice:
fully covered ranges are skipped using scope, path and source-version identity.
Optional `decision_evidence` quotes attach bounded complete source lines to
retained claims after current research has received its budget. They are disabled
by default because the first live control/quote pair showed added input without
fewer calls. Whether quotes are enabled or not, every retained decision's source
version is checked again at the compilation boundary. A quoted source can
contradict a remembered claim; neither quoting nor hashing verifies semantics.

The current runners use task-specific response protocols: research sessions and
coding runs permit different actions. Raw large results stay local and can be
queried; evidence references support expansion and audit. Cache-friendly prompt
ordering and finer per-phase protocol selection are optimization candidates,
not guarantees of cache hits, lower billing or implemented dynamic routing.

**No phantom memory:** a hash or the statement "already sent" cannot replace
evidence needed by a stateless model. A delta optimization is valid only when
the receiver acknowledges the exact retained base. A provider conversation ID
does not itself prove cached billing, retained context or bounded attention.
Necessary evidence can recur between calls; obsolete investigation output need not.

### Compaction, autoclear and retained evidence

Stratum's standalone behavior is **fresh compilation**, not transcript compaction.
Old requests and raw tool output remain in the local audit store; they are not
automatically included in the next model call. “Clear” therefore means discarding
the previous model conversation, not deleting the task, requirements, receipts,
source blobs or journal. The delegate experiment additionally creates a new
ephemeral provider thread for every packet, including repair rounds.

This does not establish a cold provider cache. Provider prefix caching and model
conversation history are different mechanisms. Nor does a local “seen registry”
make omitted source available in a fresh thread: unified edits currently require
the relevant versioned old-line ranges in the **current request**. Any future
delta/history optimization needs an explicit receiver-state contract and its own
ablation. Preserve pending tool-call/result pairs and required host instructions
before attempting a Pi history-replacement plugin; that work is not implemented.

No automatic audit deletion, storage GC, model-written compaction summary or new
host autoclear hook is added to the four-arm study. These would confound the two
factors being measured. Long-horizon context strategies remain a later experiment.

### Edit and verification boundary

Both edit formats require approved writable paths and exact whole-file versions.
Unified mode additionally uses numbered excerpts and strict old-line coordinates,
with no offset search or fuzzy context matching. All proposals validate before
candidate file installation. This is not an atomic multi-file promotion: applying
a candidate still installs files separately and preserves conflicts for explicit
reconciliation. Delete/rename and transactional recovery are not implemented.

An ordinary verifier executes project code on the host. Protecting its source
file does not isolate its verdict state from candidate code loaded in the same
process; counting JUnit elements does not authenticate their origin against an
adversary. A [synthetic probe](audits/2026-09-22-verifier-forgery.json) now
demonstrates false `verified_candidate` with three fabricated passing cases and
exit 0; this blocks production use against adversarial candidate code. The new
experiment keeps expected values, comparisons and JUnit writing
in the evaluator process, while a child returns values. Its hidden assertions
are outside indexed workspaces and model packets, but are **not** protected from
hostile same-user filesystem/process access. It is a development grader, not an
adversarial verification service. Headless-style OS containment and independent
oracle ownership solve distinct problems; neither follows from a candidate copy.

### Decisions and durable workflows

Stage state is a database record, not generated prose. Stage dependencies and
resource locks are deterministic. Model stages have role-specific inputs and
return structured proposals. Local commands provide observed exit codes and
test receipts. A model saying "passed" is never a test receipt.

Receipts bind workflow definition, inputs and source snapshot. Changes invalidate
reuse. Retrying a read-only query is safe; blindly replaying a partially executed
write is not. Interrupted actions become an explicit reconciliation state.
Timeouts terminate owned processes and fail the stage. Failed prerequisites block
descendants. Independent branches may finish. Attempts and repairs have hard caps.

Refinery's frozen acceptance tests, PFS's resource leases and Borderly's dependency
scheduler inform the design. Shipping, Jira writes, commits and deployment remain
separate actions from local implementation and verification.

### Routing and models

Today, local code performs mechanical retrieval, state management and validation;
the operator explicitly configures the inference adapter. Automatic routing
between small and larger models is not implemented as a proven optimization.
If introduced, it must be evaluated on routing errors, additional calls, latency
and total cost per correct outcome. Jev is a researched optional provider, not a
required dependency or a live-validated routing component.

### Experimental transport encoding

The working-tree `compact.py` maps full evidence/version identifiers to short
IDs inside an individual adapter request and restores typed response fields
before normal harness validation. It is intended to reduce identifier overhead,
not omit source content or replace necessary evidence with hashes. Arbitrary
source text, findings and edit bodies are not intended rewrite targets.

This path is opt-in and not yet established as safe or beneficial by the evidence
documented here. In particular, cross-request identity handling, wrong-type IDs,
malformed replies, edit preconditions and complete token accounting require
explicit tests. It is unsuitable for tasks where the model must inspect actual
hash values. See [roadmap priority 1](ROADMAP.md#1-request-encoding-validation).

### Honest accounting

Track local bytes read, indexed and returned; input/output text units; provider
input, cached-input, output and reasoning tokens when reported; all model calls;
latency; retries; dollar cost when known; and verified task outcome. Missing usage
is unknown, not zero. Token estimates must name their tokenizer or heuristic.
Count the whole serialized request, not just source excerpts.

Caching can lower billed input while leaving context pollution unchanged. Code
execution can lower round trips while still returning too much data. Compression
can lower tokens while losing the decisive exception. Evaluate these independently.

## Evaluation and completion gates

The current [four-arm protocol](../evals/factorial.py) compares substring/unified
with source-location hints off/on. Success requires observed smoke verification,
all withheld parent-owned checks, unchanged originals and the tested candidate's
unchanged bytes/modes. Abstentions, exhausted repairs, protocol errors and failed
calls remain unsuccessful attempts in the ledger. Reference fixes are used only
for local preflight, never as model input. Node executes the TypeScript fixtures
with type stripping; this is not a TypeScript type-checking benchmark.

Primary accounting is all-attempt reported input **plus output** per successful
task, with success count, paired outcomes, calls and end-to-end time also reported.
Cached tokens are included in input, not added again; reasoning tokens are not
double-counted on top of reported output. Subscription usage is not a dollar bill.
The requested and returned model identifiers are recorded, but an immutable
provider model snapshot is not established. Cache observations are separated into
zero hits, hits and unknown; uncontrolled conditions cannot support a cold-versus-
warm causal claim. Distractor fixtures do not guarantee an actually misleading
first retrieval; first evidence paths and usable location counts are recorded.

The preregistered default-candidate gate requires a complete study, complete usage,
no transport/tool contamination, zero paired success losses against substring
without locations, and at least 10% lower all-attempt tokens per success. Passing
that gate would justify review, not a universal efficiency claim or automatic
default mutation. These authored fixtures are not independently selected tasks.

Development retrieval cases are registered before running the new index. Compare
whole-file reads, bounded retrieval and (later) matched agent trajectories. Hold
model, task, checkout, tests and allowed time constant for end-to-end experiments.
Measure recall of required evidence, contradictory/stale evidence, correct
abstention, repair success and cost per verified task. Include unfavorable tasks.

Mechanical invariants: no stale current citations, budget includes request
overhead, changed/deleted sources invalidate decisions, no false success on
failed/zero-test gates, no duplicate execution on uncertain recovery, no cross-
workspace evidence, no content hidden behind an unresolvable digest.

Required later proof: native end-to-end comparisons beyond the existing Pi/OMP
loader and tool checks, matched model runs on held-out tasks,
non-code workloads, routing ablation, sustained sessions and deployment-quality
failure handling. A local retrieval benchmark alone cannot close the user goal.

## Implementation boundary (2026-09-21)

| Area | Implemented | Not yet established |
|---|---|---|
| Evidence | Versioned SQLite storage, lexical + optional local dense retrieval, JSON field projections, scope filters, stale-reference rejection | Robust semantic recall, maintained cross-language reference graph, authorization server, garbage-collection policy |
| Context | Whole-owned-request budgets, required objective preservation, dependency-backed decisions | Provider framing-inclusive hard budget, long-horizon relevance/forgetting policy, automatic recovery from required-state overflow |
| Sessions | Fresh compilation per turn, local journal, explicit action protocol, call/input/deadline limits, no uncertain-call replay | Verified answer semantics, production reconciliation workflow |
| Coding | Candidate copies, exact edits, static Python dependency hints, structured failures, cumulative budgets, cycle detection, bounded repair, frozen non-writable files, content/mode receipts, conflict-preserving application | OS sandbox, atomic multi-file application, assisted reconciliation, robust large-repo/multi-language outcomes |
| Workflows | Dependency validation, serial scheduling, independent-branch failure handling, local commands, JUnit/snapshot gates, root-wide POSIX lease | Resource-specific concurrent execution, completed-effect resumability, full parity with supplied batch workflows |
| Integration | Actual native Pi/OMP extension loaders and real subprocess tool execution; MCP stdio contract checks | Full multi-turn live-model harness comparison; extensions do not replace native history handling |
| Accounting | Exact named-tokenizer/byte counts for owned request, provider usage receipts when reported, cache split, explicit optional price assumptions | Proven dollar savings per correct task, complete OS-level local I/O/energy accounting |

The standalone coding loop is described in [the coding guide](CODING_HARNESS.md).
A controlled live three-task comparison achieved equal executable outcomes with
30.1% fewer CLI-reported input tokens. This small synthetic result does not close
the broader real-world/long-horizon outcome gate above.

The standalone `Session` runner preserves objective/requirements while model
actions change research focus or record bounded decisions. Raw attempts and
provider responses remain in `session-audit`; they do not enter subsequent prompts.
Only `research`, `remember`, `advance`, `answer` and `abstain` are accepted. `advance`
atomically saves 1–4 scoped, cited observations and changes focus in a single
reply. Fresh decisions carry exact source IDs across focus changes; stale or
out-of-scope decisions cannot authorize citations. Repeated queries are compared
after case and whitespace normalization against source snapshots. Adapter usage
is retained before reply validation, including rejected proposals. An answer is
`answered_unverified`, never a synthesized verification receipt. Shell execution
belongs to an operator-defined workflow or coding verifier, not arbitrary returned model text.

Native extensions share a process bridge, but their different execute signatures
are handled separately. Allowed scopes/database/interpreter are operator settings.
Cancellation kills the owned process group. Semantic startup can be amortized by
the persistent MCP server; native subprocess startup still has measurable overhead.

The workspace lease is single-host POSIX serialization. It does not block outside
editors, and is not a distributed lock or sandbox. Snapshots cover eligible indexed
sources, not every possible binary/build dependency. Those limits must remain
visible until stronger observation and execution isolation exist. The coding
runner snapshots all copied nonexcluded regular files and their permissions,
including binaries; excluded inputs and host state remain outside that boundary.

## Upcoming tasks, in order

1. **Finish and audit the frozen experiment.** Preserve every outcome, adapter
   failure and usage receipt; publish per-task and aggregate results, including
   cache/model limitations and whether the location treatment was exercised.
   Keep substring as default unless the declared quality/cost gate is met.
2. **Address measured edit-contract failures in a separate version.** Diagnose
   hunk formatting, visible-range limitations, unnecessary research calls and
   repair termination from actual traces. Do not change parsing, prompts or
   fixtures while collecting the current experiment or retroactively rescore it.
3. **Extend evaluation, then language support.** Use independently selected,
   larger Python/TypeScript tasks and a native targeted-read Pi baseline. Add
   maintained TypeScript definition/import resolution only if the evidence
   identifies that gap; unresolved references must stay unresolved.
4. **Make operation observable.** Phase-level CLI progress belongs on stderr,
   leaving JSON receipts authoritative and model packets unchanged. The current
   evaluator prints task boundaries; the runtime still lacks full phase progress.
   Keep test counts generated in [local-tests.json](../evals/local-tests.json).
5. **Design execution and recovery boundaries.** Evaluate Headless's containment
   wrapper/receipts before duplicating it; apply UltraBrain's verifier-separation
   lesson. Neither integration is installed. Recovery must preserve concurrent
   edits and uncertain effects; per-file rename is not atomic application.

Research inputs remain distinct from integrations: Cairn informs contested versus
insufficient evidence; the optional Umwelt-inspired impact path orders tests,
runs priority tests in a bounded byte copy, then runs the full discovered suite
on the original checkout as an acceptance gate, with no test omission; external
state still needs OS/process isolation;
Actweave informs deterministic replay of observed calls. Syntra and Jev routing,
ANN indexes, more hosts, compact-ID tuning, delete/rename, copy-on-write and a
history-replacing Pi hook stay outside this measurement cycle. Version control
and CI remain explicit follow-up work, not completed provenance claims.
