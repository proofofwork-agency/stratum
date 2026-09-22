# Outside review: coverage, corrections and next proof

The supplied review is useful, but implementation, measurement and production
assurance are different kinds of coverage. Its ratings are opinions; its forecast
of 60–90% token savings is not a measured result.

## Coverage today

| Topic | What is covered | Remaining boundary |
|---|---|---|
| Context and memory | Fresh owned-request compilation, scoped versioned evidence, invalidated findings | No provider-framing-inclusive hard limit; incomplete retrieval and long-horizon relevance remain risks |
| Coding controls | Structured proposals, exact edit preconditions, candidate copies, frozen tests, explicit promotion | Not an OS sandbox; trusted verification executes project code; multi-file promotion is not atomic |
| Verification | Observed process/test receipts; failures and zero-test gates rejected | Passing selected tests is not universal correctness; source citations do not prove conclusions |
| Accounting | Named local meter, reported usage when available, cache split, bounded calls | Human review, index amortization, full I/O/energy, retention and actual bills are not a complete task ledger |
| Integrations | Standalone owner, Pi/Oh My Pi retrieval plugins, MCP | Plugins do not replace the host's history or own all its calls |
| Evidence | Small live coding comparison; native Pi scripted efficient baselines; negative results retained | No representative live competitor benchmark, independently held-out task corpus or reliable population estimate |
| Recovery | Journal, leases, uncertain-effect reconciliation state, no blind replay | No production automatic reconciliation, distributed lock, or general retry guarantee |

Core Python uses the standard library, but execution requires external `rg` and
SQLite FTS5; optional tokenization and semantic retrieval add dependencies.
Missing `rg` is an installation failure, and installation diagnostics are still
part of product quality. A candidate directory is edit isolation, not protection
from hostile code. Treating evidence as data reduces an attack surface; it does
not eliminate prompt injection.

## Corrections to the 50% argument

1. The historical live result is 59,900 → 41,880 CLI-reported input tokens
   (**30.1% less**) and 20,762 → 2,753 local `cl100k_base` units. These are two
   different meters. Subtracting 2,753 from 41,880 does **not** establish exactly
   39,127 removable framing tokens. The action schema is already in the owned
   packet. The discrepancy motivates investigation, not a quantified attribution.
2. `stratum/model.py` already provides the explicit direct HTTP adapter. Its
   documented initial target is the DeepSeek chat-completion contract; compatibility
   with another endpoint needs testing. Direct HTTP removes a CLI layer but still
   has messages, instructions, formatting and provider-specific tokenization.
   Owned JSON units are not automatically billed tokens.
3. Compare both arms through the same transport. Direct-API Stratum versus a
   CLI baseline changes more than the harness. A useful design has separate
   transport and context-strategy factors; record model/settings and keep them
   fixed wherever supported. Model/provider changes require their own comparison.
4. Cached input is still context. Prefix reuse may reduce cost and latency, not
   the number of input tokens. Rates and write charges vary by model. Current
   [official OpenAI cache documentation](https://developers.openai.com/api/docs/guides/prompt-caching)
   requires prefix compatibility and describes model-specific read/write pricing;
   a blanket tenfold billing discount is not a valid task-cost model.
5. The live coding baseline is full-workspace/history replay, not a native
   competitor. But the project also has a [native Pi scripted comparison](../evals/native-context-v1.json)
   with targeted reads and fresh sessions. That is stronger than only a full-file
   comparator, while still not proving live reasoning or coding superiority.
6. The first malformed-citation run's usage was recovered and retained in
   [the session report](../evals/session-live-state-v1.json). Truly missing usage
   remains unknown. Withheld assertions in coding fixtures are not independently
   selected held-out tasks.

For intuition only, with the historical baseline fixed at 59,900, a 50% input
target means at most 29,950 tokens. That requires about **28.5% less than the
current 41,880**, not a further 50% cut. An 80% target means at most 11,980.
Neither threshold predicts what will happen with a stronger baseline.

## Tested response to the memory recommendation

Exact complete source-line values and complete structural projections now carry
their location and a source-data grade. Substrings, lost indentation, paraphrases
and inferred claims cannot gain that grade. Source freshness remains mandatory;
matching text does not prove truth or adequate context. Repeated references share
initial resolution within a compilation only, avoiding redundant work without
carrying stale resolutions across calls. The current measured suite result is
in [local-tests.json](../evals/local-tests.json), not a separately maintained count.

| Development comparison | Calls, control → quotes | Owned units | CLI input tokens | Outcome |
|---|---|---|---|---|
| [V1](../evals/source-memory-live-v1.json) | 3 → 3 | 1,671 → 1,841 | 40,858 → 41,035 | Both correct |
| [V2](../evals/source-memory-live-v2.json), shorter protocol, reverse order | 3 → 3 | 1,622 → 1,687 | 40,813 → 43,408 | Both correct |

No call or input saving was demonstrated. The protocol changed between pairs, so
do not pool them as identical repetitions. Each uses the same small authored
three-file task; model identity was not pinned and cache/backend conditions were
uncontrolled. This supports source classification and records a negative
efficiency result, not a production quality or cost claim.

## Priority: make a defensible 50% test

1. **Freeze an independent task set and acceptance tests.** Include multi-file
   changes, failed first edits, misleading retrieval, long investigations and
   short controls. Set quality and abstention criteria before seeing results.
2. **Use efficient matched baselines.** Hold source checkout, model/settings,
   transport, permissions and call/time limits constant. Compare compiled context
   with targeted context and appropriate host session management, not just replay.
3. **Record the whole task.** Keep every attempt, failed run, output, reasoning
   usage when exposed, cached/uncached input, cache writes when applicable, cold
   and warm setup, retrieval, tests, latency, memory and review effort. Unknown
   values remain unknown; don't silently exclude expensive failures.
4. **Test call avoidance before further ID compression.** Measure first-proposal
   correctness and repair rounds. Preserve necessary evidence and requirements.
   Smaller context that increases failures is not a win.
5. **Repeat and report uncertainty.** Counterbalance arm order; separate warm and
   cold cache conditions; publish all results and paired uncertainty. Define
   allowable quality differences in advance. Report input and total tokens
   separately from estimated model cost and human-inclusive total cost.

For a fixed workload, a model-cost efficiency measure is total model cost across
all attempts divided by independently verified completions. Also report success
rate and per-task paired results: this ratio alone can hide which tasks failed.
Only call a 50% reduction established for the tested workload if quality clears
its predeclared gate and the measured reduction, including uncertainty, supports
that threshold. General 80% savings and superiority over every harness remain
open goals. Novelty also remains an integration claim, not an assertion that no
other tool or paper has similar mechanisms.

## Second review: decisions rather than blanket acceptance

- **Accept:** thin matched transport studies, independent Python/TypeScript task
  sets, real Pi-loop baselines, losses retained, progress visibility, package/CI
  hygiene and a single measured test-count report. The new
  [suite runner](../integrations/check.py) produces
  [local-tests.json](../evals/local-tests.json); headline docs link to it instead
  of maintaining separate counts. It is not an active hosted CI run.
- **Edit contract:** prioritize a strict context-hunk proposal experiment, keeping
  whole-file digests, exact paths and frozen tests. Delete/rename need explicit
  authorization and recovery semantics. The review's assertion that substring
  edits cause real-world thrashing is plausible but not demonstrated by our
  current data; compare protocols rather than assume a winner.
- **Host seam:** Pi's transform hook is real, but replacing native history must
  preserve pending tool-call/result relationships and required host instructions.
  Existing retrieval plugins are not full context-compilation integrations.
- **Large-repo cost:** measure cold copy/index versus repeated refresh separately.
  Do not substitute hard links or writable symlinks for isolation: project code
  could mutate the original. Safe overlays require an enforced read-only base
  and an execution boundary, not just a different Python path layout.
- **Promotion:** stage all files and offer assisted recovery, but do not call
  several per-file renames plus rollback atomic. Concurrent readers can see
  intermediate states, rollback can conflict with human edits, and crashes can
  interrupt it. A true snapshot switch needs a different workspace boundary.
- **Adversarial proof:** `test_retrieved_injection_cannot_edit_verifier_or_declare_success`
  places hostile instructions in retrieved source, then uses a deterministic
  adapter to attempt the forbidden verifier edit and claim success. The runtime
  rejects it; original and candidate source remain unchanged. This tests the
  enforcement boundary, not a real model's injection resistance or a sandbox.
- **Research restraint:** diagnostic-location targeting already underway remains
  opt-in, with boundary tests rather than a claimed saving. No further routing,
  vector-store or host expansion before stronger edit/outcome evidence. See the
  [Jev assessment](JEV.md) for why routing remains a later experiment.

Git initialization remains coordinator/human-owned under the project rules.
Neither versioned source evidence nor test reports substitute for repository
history, hosted CI or release provenance.
