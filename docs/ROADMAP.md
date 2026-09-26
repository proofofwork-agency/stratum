# Stratum roadmap

This is the central roadmap for the experimental harness and its retrieval
integrations. It describes priorities and evidence required to close them, not
release promises. See [the README](../README.md) for usage and
[architecture](ARCHITECTURE.md) for mechanisms and boundaries.

**Current state:** the independent `gpt-6-sol` four-arm study completed 48/48
runs with full usage receipts and retained the `substring` default. The supported
standalone CLI now requires the parent-owned Docker oracle for JSON-callable
Python functions. Six local suites and six clean wheel smokes pass. The corrected
[Oh My Pi paired comparison](OMP_PLUGIN_EVAL.md#compact-tool-paired-result)
completed on five authored retrieval questions. [TASKS.md](TASKS.md) contains the full
suggestion register and study history.
[RESEARCH_NOTES.md](RESEARCH_NOTES.md) preserves the detailed sibling-project and
Syntra research. Numbered areas below are broader gates, not permission to resume
compact-ID tuning or add routing before the current experiment is audited.

## North star

Reduce total cost and context consumption per correctly completed task while
preserving task quality, source freshness and explicit execution controls.
Measure failed attempts, output, retries, retrieval, verification, latency and
memory—not just the smallest prompt. A general 80% reduction and superiority
over every other harness remain unproven goals, not product guarantees.

## Current position

| Area | Status | What remains to prove |
|---|---|---|
| Standalone research and coding loops | Implemented, experimental | Reliable outcomes on larger, independent tasks |
| Pi/Oh My Pi plugins and MCP retrieval | Implemented; native plugin checks recorded | Matched end-to-end host workflows; plugins do not replace host history |
| Budgets, source versions, overlap suppression and candidate verification | Supported CLI uses parent-owned Docker oracle and isolated adapter; six wheel smokes reject the known forgery | Broader task types, lower-level operator API safety, recovery and sustained scale |
| Streaming semantic retrieval | Implemented; own-algorithm memory ablation recorded | Real-model and large-corpus end-to-end economics |
| Combined `advance` action | Implemented; scripted savings and live smoke recorded | Repeated live quality/cost advantage, not just fewer scripted calls |
| Optional decision excerpts | Implemented, off by default | Their added context must earn a quality or total-cost benefit |
| Exact source-valued findings | Implemented; whole-line/projection checks in the generated suite report | Two live development pairs saved no calls and added input; longer-task benefit remains unproven |
| Strict multi-hunk edits | Opt-in; exact coordinates/context and visible-line gate; offline fixture comparison | Live accuracy and whole-task economics, deletion/rename with recovery semantics |
| Request-local compact IDs | Working-tree opt-in experiment | Round-trip integrity, stale-response handling and live outcomes |
| Universal efficiency leadership | Not established | Representative, reproducible comparisons with independent grading |

## 1. Request encoding validation

Following the [outside review](OUTSIDE_REVIEW.md), matched whole-task measurement
in priority 3 takes precedence over further identifier micro-optimization.
Direct HTTP transport is already implemented; the missing proof is a matched
live comparison, not another adapter. Keep transport, tokenizer, model and cache
economics distinct when attributing savings.

Reduce repeated identifier and protocol overhead without changing source content
or weakening validation. First evaluate compact IDs; then consider stable prompt
ordering and task-phase-specific protocol overhead where measurements justify it.

Exit gates:

- Typed references and edit versions round-trip exactly; unknown, wrong-type and
  stale/cross-request identifiers cannot silently authorize a different operation.
- Source text, paths, findings, edit bodies and required instructions are preserved.
- Malformed replies fail closed, with available usage retained.
- Measure the full serialized request and response, including codec instructions;
  include small requests where encoding may cost more than it saves.
- Run cited-answer and actual edit/test cases against a matched control. Keep the
  feature opt-in until both correctness and benefit have evidence.

## 2. Evidence-backed memory on longer tasks

Investigate storing concise, exact source quotations as findings instead of
duplicating a paraphrase plus an excerpt. Keep observations separate from
inferences, and preserve original objectives and unresolved requirements.

Exit gates:

- Changed, deleted, contradictory and out-of-scope sources are handled correctly.
- Retained state does not silently lose necessary facts to meet a budget.
- Multi-file, multi-turn tasks test both short controls and long investigations.
- Report total calls and correct outcomes, including cases where the model still
  needs to re-read a source. The existing excerpt experiment showed no call saving;
  that negative result remains part of the evidence.

## 3. Competitive outcome benchmark

Move from synthetic development checks to fixed task sets with independent
acceptance criteria. Compare the standalone harness with native host execution,
starting with Pi/Oh My Pi and extending to other reference harnesses as supported.

Exit gates:

- Freeze task inputs, checkouts, model/settings, tool permissions and limits.
- Include efficient baselines, such as targeted reads and appropriate session
  resets, rather than only full-file replay.
- Cover multi-file coding, longer repairs, adverse retrieval and non-code tasks.
- Retain failures and all trials; separate owned units, reported tokens, cache,
  billing uncertainty, peak memory and elapsed time.
- Publish a claim only for the workload and conditions actually measured. Plugin
  load checks or a scripted model do not establish comparative coding ability.

## 4. Repository-scale economics

Improve incremental indexing, repeated freshness work, embedding startup and
storage retention. Extend dependency-aware retrieval with maintained parsers or
language-server data for more languages, not a regex pretending to be a call graph.

Exit gates:

- Measure cold indexing, warm queries, refresh I/O, embedding inference, RSS and
  disk growth separately on repositories larger than the development fixtures.
- Validate rename/delete handling and source-version invalidation.
- Preserve evidence needed for audit when introducing retention or garbage
  collection; make destructive retention policies explicit and operator-controlled.
- Show improved economics without reducing required-evidence coverage or outcomes.

## 5. Recovery and execution hardening

Add assisted reconciliation for interrupted effects, stronger execution isolation
and carefully scoped concurrency. Candidate copies are not an OS sandbox, and
multi-file application is not atomic today.

Exit gates:

- Inject failures around writes, verification, application and process termination.
- Recover or clearly expose uncertain effects without automatic duplicate actions.
- Define sandbox and permission boundaries for untrusted project code.
- Validate concurrency against workspace/resource ownership; do not treat a
  single-host lease as a distributed lock.

## 6. Optional routing and broader adoption

Only add automatic model routing if it improves total cost per correct outcome,
including misroutes and escalation. Expand language, provider and host support
through explicit contracts and integration tests. Do not make experimental remote
services a prerequisite for local retrieval.

Exit gates: matched routing ablations, documented compatibility, installation and
failure-path checks, and observable accounting. Lower advertised model prices
alone do not demonstrate lower task cost.

## Evidence and documentation discipline

Existing experiments and their limitations are linked from
[technical overview: evidence so far](../TECHNICAL_OVERVIEW.md#results) and the
[v1 harness overview](../TECHNICAL_V1_HARNESS.md). They are development evidence, not
substitutes for the gates above.

For each material behavior change:

1. Update the README's explanation, usage and limitations if user-visible behavior
   changes; keep setup examples aligned with actual options.
2. Update architecture ownership, data flow and safety boundaries.
3. Update this roadmap's status only when an artifact or check supports it; retain
   remaining gates rather than treating implementation as proof.
4. Link measurement reports with their workload, comparator and limitations.
   Preserve unfavorable results and distinguish historical from current behavior.
5. Check local links and Mermaid syntax. Keep detailed evidence in reports rather
   than multiplying inconsistent headline numbers across documents.

Dates and performance promises should follow verified release evidence, not be
invented to make this roadmap look complete.
