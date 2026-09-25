# Token reduction evidence (2026-09-23)

> **Correction notice (2026-09-23, coordinator audit).** Several headline numbers in this
> document were re-checked against raw per-call data in the
> [claims integrity audit](audits/2026-09-23-claims-integrity/REPORT.md). The binding caveats are:
> - The "v19b 8/8, −60.75%" structural result is **7/8 without answer-key feedback**, and uncached input+output rose 63.2%.
> - The "v19b 5-turn −72.39%" run used the **v16** wheel with an answer-key verifier that the baseline lacked; uncached input+output rose 42.9%.
> - The 95.92% / 65.12% census is **69% steelseed-derived** and is withdrawn as a representative workload statistic.
> - The virtualize V2 (−63.31%) and two-edit (−51.66%) results are best-case synthetic fixtures (filler files plus kept declarations).
> - "48/48" Sol rows means rows completed; 25/48 tasks succeeded.
>
> No result here supports a global or heavy-coding reduction claim. New claims come only from
> the multi-language held-out Heavy Coding Gate v1 (`docs/proposals/heavy-coding-gate-v1-draft.md`).

## Stratum 1.0 (2026-09-25)

1.0 is the release of the context extension ([`extension/`](../extension/), [changelog](../CHANGELOG.md)). Its token evidence is the two screens below. Its core is the screened stratum-v2 bundle.
- The 1.0 additions are the issue boundary, requirement hits and the stability changes.
- Their evidence is DEV only: pilots on burned screen-2 sequences against historical controls, and a release check against concurrent vanilla runs ([1.0 DEV validation](proposals/stratum-1.0-dev-validation.md)).
- None of it is a held-out result, and none of it supports a general reduction claim.

## Heavy Coding Gate v1 held-out screen (2026-09-23)

The first held-out result under a frozen, pre-registered protocol ([results](proposals/heavy-coding-gate-v1-screen-results.md), [protocol](proposals/heavy-coding-gate-v1-screen-protocol.md)):

- **Primary (5 sealed single tasks in TypeScript, Python, Rust, C# and Go × 2 repeats): no reduction.** stratum-v2 used 1.121× the tokens of vanilla (task-cluster bootstrap 95% interval −24% … +36%), 1.17× the cost and 0.93× the wall time. Quality was equal. The ratio is dominated by one task that every arm failed (ts-pi-01, 1.45×); the other four tasks were lower (0.56–0.98), but the pre-registered endpoint counts every task.
- **vs RTK:** 1.04× the tokens.
- **Secondary (2 sealed three-issue sessions × 2 repeats):** 0.477× the tokens, 0.52× the cost and 0.32× the wall time, with every issue passed in both arms. The vanilla agent waited 1,254 s on backgrounded full test suites and stratum-v2 waited none. This is secondary and small (4 pairs); it does not rescue the primary endpoint.
- DEV3 had suggested R_tok 0.684; it did not replicate on the held-out tasks.

## Long-Session Gate screen 2 (2026-09-24)

This is the confirmatory long-session screen under a frozen, pre-registered protocol ([results](proposals/long-session-gate-screen2-results.md), [protocol](proposals/long-session-gate-screen2-protocol.md)).

- **Primary: "quality regression".** The screen ran 6 sealed three-issue sequences × 2 repeats, from 4 repositories in C#, TypeScript and Python.
  - stratum-v2 used 0.689× the tokens of vanilla, with a sequence-cluster bootstrap 95% interval of −42% … −14%. Cost was 0.77× and wall time 0.95×.
  - On one sequence it passed one issue fewer than vanilla: 3 vs 4 over two repeats. The pre-registered gate allows no sequence to lose issues, so the saving is not confirmed at equal quality.
  - Over all sequences, stratum-v2 passed 28 of 36 issues and vanilla 27.
  - A post hoc, assumption-dependent calibration found a high modeled false-alarm rate for the pre-registered gate. It does not change the "quality regression" outcome. See the screen-2 results for the assumptions and counts.
- **Tokens and speed.** All six per-sequence token ratios were between 0.471 and 0.997, but the binding quality regression rules out a saving claim at equal quality. The three sequences that no run fully solved held 82% of the tokens. Screen 1's long-session speed-up (wall ratio 0.317) did not replicate.
- **Uncached input + output** rose to 1.50×. stratum-v2 committed 20 checkpoints over its 12 runs.
- **Interruption.** A macOS restart interrupted run 16. The chain was re-invoked once, as the protocol allows, and the interrupted run was retried. The results disclose both.

Stratum's tested OMP extension for source questions is
[`integrations/omp-prefetch.ts`](../integrations/omp-prefetch.ts). It uses the
existing, explicitly indexed Stratum scope. When a prompt names one scope and
source path, it injects a bounded fresh excerpt before the first model turn.
For prompts naming a configured repository without a path, it can inject exact
declaration locations. The extension is an optional variant; the base
`integrations/omp.ts` remains available. Native OMP 18.2.9 loading, real Python
subprocess, freshness, scope, budget and cancellation checks pass with
`bun integrations/smoke.mjs omp <installed-package-path> prefetch`.

Configure `STRATUM_DB`, `STRATUM_SCOPES` and `STRATUM_PYTHON` as in the
[technical overview](../TECHNICAL_OVERVIEW.md#the-python-package-v1). If the prompt uses a different prefix
from the indexed scope, set an alias, for example
`STRATUM_PREFETCH_PREFIXES='{"oh-my-pi":"omp"}'`. The prefix must still map to
an allowed indexed scope. Use OMP's normal `read` tool with the extension so
compact tool mounting remains active.

## Paired model results

All percentages below use **all OMP-reported model tokens**, including cache
reads. Input, output and cache reads are retained separately in the receipts.
OMP dollar figures are estimates. Each pair used the same model, prompt,
source checkout and grader across arms. The source questions were written for
this project; they are independent of the plugin implementation but are not a
representative external task sample.

| Workload and model | Correct, Stratum / baseline | Total tokens, Stratum / baseline | Change | Wall time, Stratum / baseline |
|---|---:|---:|---:|---:|
| [16 new source questions](audits/2026-09-23-omp-glm-prefetch-validation-pair-results.json), GLM-5.3-Flash | 16/16 / 16/16 | 103,450 / 385,959 | 73.2% fewer | 96.444 / 383.107 s |
| [4 Python coding tasks](audits/2026-09-23-omp-glm-coding-pair-results.json), GLM-5.3-Flash | 3/4 / 3/4 | 168,828 / 171,428 | 1.5% fewer | 151.574 / 185.545 s |
| [4 Python/TypeScript coding tasks](audits/2026-09-23-omp-glm-coding-bundle-pair-results.json), GLM-5.3-Flash | 3/4 / 3/4 | 215,130 / 149,768 | 43.6% more | 203.680 / 159.066 s |
| [2 coding guidance tasks](audits/2026-09-23-omp-glm-coding-guidance-pilot-results.json), GLM-5.3-Flash | 0/2 / 2/2 | 39,071 / 104,044 | Less, but quality failed | 48.796 / 100.720 s |

The standalone `stratum code` path also has an OMP model adapter. It supplies
complete version-checked source to a tool-free GLM turn, optionally performs a
second edge-case review, converts the answer to guarded edits, and verifies the
candidate with Stratum's Docker oracle. This differs from loading an OMP
retrieval plugin into an ordinary coding agent.

| Six authored Python coding tasks | Stratum direct adapter with review | Earlier OMP read/edit agent |
|---|---:|---:|
| Hidden acceptance passed | 6/6 | 5/6 |
| All-attempt total model tokens | 102,092 | 240,389 |
| Sum of wall time | 150.299 s | 264.629 s |

That is **57.5% fewer reported tokens** and **43.2% less time** on this
development set. The [Stratum receipt](audits/2026-09-23-omp-glm-direct-product-pilot-v4-results.json)
links every raw provider event log; the OMP baseline is the off arms of the
[first](audits/2026-09-23-omp-glm-coding-pair-results.json) and
[second](audits/2026-09-23-omp-glm-coding-bundle-pair-results.json) coding
pairs. The tasks influenced the direct-patch and review design, and Stratum
received parent-owned smoke-test feedback while the ordinary OMP agent did
not. An earlier direct-product pilot used zero provider calls because its
source-format parser rejected valid evidence; the next pilot undercounted a
malformed response. Their
[first](audits/2026-09-23-omp-glm-direct-product-pilot-results.json) and
[second](audits/2026-09-23-omp-glm-direct-product-pilot-v2-results.json)
receipts remain separate. A [no-review pilot](audits/2026-09-23-omp-glm-direct-product-pilot-v3-results.json)
passed only 5/6 hidden cases. The six-task gain requires independent
validation with an equally capable baseline before it can support the global
50–60% claim.

A subsequent [six-task new-source trial](audits/2026-09-23-omp-glm-new-coding-validation-results.json)
gave the ordinary OMP agent 6/6 and Stratum 5/6. Stratum used 71,331 versus
247,362 tokens, but the quality gate failed: one buggy implementation passed
the visible smoke test, so `stratum code` returned `already_passes` and never
asked the model to address the objective. This is a product limitation, not a
benchmark exclusion. The opt-in `require_edit` setting was added after seeing
that failure. A [new paired run on the same tasks](audits/2026-09-23-omp-glm-new-coding-validation-v2-results.json)
gave 6/6 in both arms and 85,240 versus 192,257 tokens (55.7% fewer), with
97.855 versus 171.089 seconds. Because the fix was motivated by this task set,
the second run is development evidence. The first run remains in the audit and
must be included when assessing generalization.

A second untouched
[six-task coding holdout](audits/2026-09-23-omp-glm-final-coding-validation-results.json)
failed the quality gate for the CLI adapter: Stratum 4/6 versus OMP 6/6,
despite 93,465 versus 198,029 tokens. One model response used a direct file
map instead of a `files` wrapper; another required a repair turn in which OMP
activated an MCP browser tool even with `--no-tools`. The adapter failed
closed, and all 13 Stratum provider turns are retained. This is a negative
result for the earlier CLI transport.

The adapter now uses a restricted OMP SDK session with no built-in, extension,
file, shell or MCP tools, a small explicit system prompt, and exact model
identity checks. The SDK script is included in the wheel. On a development
rerun of those same six tasks and a second development rerun of the first six,
both arms passed 12/12. The paired receipts are
[set A](audits/2026-09-23-omp-glm-sdk-coding-pilot-results.json) and
[set B](audits/2026-09-23-omp-glm-sdk-coding-second-pilot-results.json).

| Twelve authored Python coding tasks | Stratum restricted SDK | OMP full agent |
|---|---:|---:|
| Hidden acceptance passed | 12/12 | 12/12 |
| All-attempt total model tokens | 10,595 | 442,780 |
| New input plus output tokens | 9,315 | 23,772 |
| Cache-read tokens | 1,280 | 419,008 |
| Sum of wall time | 174.185 s | 356.251 s |
| Provider turns | 24 | 73 |
| Stratum SDK tool calls | 0 | — |

This is **97.6% fewer total model tokens** and **51.1% less wall time** in the
measured development workload. The SDK removes OMP's large general agent
prompt and repeated tool turns by sending only the objective, versioned source
and bounded verifier result to the model. A local verifier and an optional
second review still cost time. The model-token saving excludes no attempted
provider turns: raw SDK and baseline events are in each receipt. The same
tasks were used during design and troubleshooting, and they are small
JSON-callable Python functions. The result cannot be extrapolated to arbitrary
repository coding, other models, or the user's actual OMP workload.

An experimental [restricted SDK agent with standard read/grep/bash/edit/write tools](audits/2026-09-23-omp-glm-restricted-tools-pilot-results.json)
also passed 6/6 of one previously used set. It used 92,752 total tokens versus
198,029 for the earlier full OMP baseline, **53.2% fewer**, but wall time was
202.370 versus 206.652 seconds. The baseline was not contemporaneous and one
task was piloted before the protocol was frozen. This tool-capable runner is
kept in [`evals/omp_restricted_tools.mjs`](../evals/omp_restricted_tools.mjs)
as an experiment. It does not have a general candidate-copy and promotion
contract, so it is not the shipped Stratum coding path.

A follow-up [guarded SDK tool pilot](audits/2026-09-23-omp-guarded-tools-pilot-results.json)
replaced built-in file and shell tools with three explicit candidate-root tools:
`source_read`, `source_search` and version-checked `source_edit`. There is no
shell, MCP, extension or ambient file tool in this restricted session. The
parent grader checks hidden outcomes and the changed-file allowlist. The six
previously used Python tasks passed 6/6 with 18,728 reported tokens and
131.410 seconds; the earlier full OMP baseline passed 6/6 with 198,029 tokens
and 206.652 seconds. That is 90.5% fewer tokens and 36.4% less time on this
development set. The full OMP baseline was not contemporaneous, the first task
was smoked before the protocol, and the two initial failed schema attempts
plus one successful smoke remain in the [setup audit](audits/2026-09-23-omp-guarded-tools-setup-attempts.json).
The pilot source and raw model events are linked from the receipt. This is
evidence that a small guarded tool surface can preserve quality on these tasks,
not independent proof of broad 50–60% savings. The later `stratum code`
`agent_model` route now adds candidate copy, external Docker verification and
explicit promotion. The current [installed-wheel TypeScript model smoke](audits/2026-09-23-guarded-wheel-v4-ts-model-smoke.json)
passed three parent-owned command cases with 3,217 reported tokens. The
[six-platform wheel gate](audits/2026-09-23-guarded-v4-matrix-summary.json)
passed 1,182/1,182 tests. This one-task product smoke cannot validate the broad
percentage.

## External TypeScript edit precision, September 23

The [eight-task external fixture pair](audits/2026-09-23-omp-external-edit-pair-results.json)
used hard and nightmare TypeScript edit cases from OMP's own fixture archive.
Both arms achieved 7/8 exact byte matches. The v4 guarded wheel used 192,546
versus 245,711 reported logical tokens, **21.6% fewer**, but its estimated
provider cost was 17.4% higher and wall time 25.7% higher. On long files,
`source_read` returned an entire file even when the edit needed a few lines.

A bounded-excerpt and search-hash change was tested on two reused development
cases, then on [eight untouched external cases](audits/2026-09-23-omp-external-edit-v5-holdout-results.json).
The v5 holdout used 90,191 versus 181,227 logical tokens, **50.2% fewer**,
and estimated provider cost fell 36.5%. It **failed the quality and speed
gates**: 6/8 exact versus 7/8 for OMP, and 472.7 versus 139.3 seconds. One
repeated identifier triggered the unique-substring edit constraint and the
agent timed out; one large composite edit remained incomplete after two rounds.
These failures remain in the all-attempt totals. The bounded-excerpt version
is experimental; the [v4 product gate](PRODUCT_GATE.md) remains the last fully
verified wheel. A further atomic multi-replacement tool was then added.

On two reused v5 failures, that new tool produced exact edits with far fewer
tokens; these are development reruns. A separate [eight-task v6 external
holdout](audits/2026-09-23-omp-external-edit-v6-holdout-results.json) used
previously unseen fixture IDs, including four nightmare cases. Both full OMP
and Stratum passed 8/8 exact byte comparisons. Stratum used 50,332 versus
241,318 reported logical tokens (**79.1% fewer**), $0.004479 versus $0.012794
estimated provider cost (**65.0% lower**) and 191.6 versus 211.4 seconds
(**9.4% faster**). All raw model events and per-task outcomes are retained.
This supports a strong gain on external single-file edit precision. It still
does not prove 50–60% global savings on persistent multi-file coding sessions
or non-code work. The [v6 six-platform wheel gate](audits/2026-09-23-guarded-v6-matrix-summary.json)
subsequently passed 1,182/1,182 tests, zero skips and six wheel smokes; its
packaged Python and SDK script bytes match the source.

A [five-turn persistent coding session](audits/2026-09-23-omp-persistent-edit-session-results.json)
then applied five previously unused external edits to distinct files in one
evolving repo. The ordinary OMP RPC agent retained the first user turn in its
history throughout; Stratum started a fresh bounded model context for each
verified edit and promoted each passing candidate. Stratum made 5/5 target
files and full repo states exact; OMP made 4/5 target files exact and, after
one missed edit, only 1/5 cumulative repo states exact. Stratum used 38,638
versus 108,362 logical tokens (**64.3% fewer**) and $0.003788 versus $0.005271
estimated provider cost (**28.1% lower**). It took 123.0 versus 57.4 seconds
(**114.5% slower**). This supports context and token reduction in one real
persistent session, while exposing a serious speed deficit. These edits are
still separate single-file instructions; multi-file repair and non-code work
remain unverified.

An experimental first-prompt source excerpt reduced model rounds and time on
the same five tasks in a development rerun. Its separate [five-turn external
holdout](audits/2026-09-23-omp-persistent-edit-v7-holdout-results.json) failed
quality on turn three: the candidate did not exactly match the requested
codeblock move. The evaluator then withheld promotion of later verified target
files because it required the earlier file to be correct. Those later turns
cannot establish a valid full-session comparison. All provider calls remain
in the receipt. The [experimental script](../evals/omp_guarded_v7_prefetch.mjs)
was removed from the product path. A [v6 diagnostic rerun](audits/2026-09-23-omp-v6-block-move-diagnosis.json)
of that same failed task passed exactly in 24.3 seconds and 11,514 tokens.
This reused-task diagnosis supports keeping v6 as the current gated wheel; it
does not repair the invalid v7 holdout.

A [blind two-module repair pilot](audits/2026-09-23-omp-multifile-transcript-results.json)
used coupled TypeScript modules from OMP with injected JSONL carry and host
error regressions. A public smoke passed on the broken fixture; three hidden
Docker cases failed there and passed on the original source before the paired
run. Both ordinary OMP and installed Stratum v6 passed all hidden cases and
preserved the protected third file. Stratum used 16,750 versus 32,695 logical
tokens (**48.8% fewer**), $0.001193 versus $0.002204 estimated provider cost
(**45.9% lower**), and 38.4 versus 36.3 seconds (**5.6% slower**). The
[frozen protocol](audits/2026-09-23-omp-multifile-transcript-protocol.json)
records source and plan hashes. This extends the evidence to one coupled
multi-file repair, but its sample size and token saving fall short of a broad
50–60% claim. A pre-run setup failure, which saved no model output, has a
separate [setup-attempt protocol](audits/2026-09-23-omp-multifile-transcript-protocol.setup-attempt.json).

The [persistent grader](../evals/persistent_grade.py) now separates each
turn's exact target edit from the cumulative repository state. Its focused
[tests](../tests/test_persistent_grade.py) cover promotion of a valid later
edit after an earlier miss and protection of unrelated files. Future
persistent-session comparisons can report both outcomes without letting one
earlier miss contaminate later target grading.

An experimental numbered-line editing surface passed four reused development
fixtures with 20,564 versus 26,426 v6 tokens and shorter aggregate time.
The installed v10 package was then tested on [eight previously unused external
tasks](audits/2026-09-23-omp-v10-lines-holdout-results.json), with four hard
and four simple edits under a [frozen protocol](audits/2026-09-23-omp-v10-lines-holdout-protocol.json).
Both systems passed 7/8, but **different tasks failed**: Stratum removed too
much of a duplicated block that ordinary OMP fixed, while ordinary OMP missed
a sibling-block swap that Stratum fixed. Stratum used 107,930 versus 181,006
logical tokens (**40.4% fewer**), $0.008990 versus $0.010384 estimated cost
(**13.4% lower**), and 300.0 versus 165.6 seconds (**81.1% slower**). A distant
block move alone cost Stratum 43,687 versus 19,722 tokens. Thus v10 failed
quality parity per task, token target and speed; its source and parser were
restored byte-for-byte from the gated v6 wheel. The retained experimental
[script](../evals/omp_guarded_v10_lines_only.mjs) and raw events show why
more precise local block operations are needed before another product trial.
As a retrospective control, the unchanged installed v6 wheel solved all eight
of the v10 holdout tasks exactly in a separate
[rerun](audits/2026-09-23-v6-on-v10-set-diagnostic.json): 78,963 tokens,
$0.007397 estimated cost and 195.8 seconds, versus the recorded OMP 7/8,
181,006 tokens, $0.010384 and 165.6 seconds. An earlier
[single-task v6 diagnosis](audits/2026-09-23-v6-move-diagnostic.json) repeated
one of those tasks and used another 8,559 tokens, $0.000824 and 27.4 seconds.
Counting that extra attempt conservatively gives 87,522 tokens (**51.6%
fewer**), $0.008221 (**20.8% lower**) and 223.2 seconds (**34.8% slower**).
The v6 comparison was run after seeing the v10 results and reuses a task, so
it is diagnostic rather than an independent v6 holdout. It does show that
replacing the exact-substring tools with numbered-line edits caused the
quality and latency regressions in this set.

A narrower local operation now removes the second of two adjacent identical
blocks after checking the whole-file hash, exactly two matching start lines,
block equality and a unique match. It sends only a literal and hash through
the model, then edits the candidate locally. The [first new TypeScript
holdout](audits/2026-09-23-omp-v11-duplicate-holdout-results.json) passed
3/3 for Stratum versus 2/3 for OMP and used 17,379 versus 42,399 tokens
(**59.0% fewer**), with higher wall time. A second [new Go/TypeScript
holdout](audits/2026-09-23-omp-v11b-cross-language-holdout-results.json)
passed 3/3 versus 2/3 and used 13,129 versus 46,462 tokens (**71.7% fewer**),
$0.001318 versus $0.002741 estimated cost (**51.9% lower**) and 46.7 versus
40.1 seconds (**16.4% slower**). The [frozen protocol](audits/2026-09-23-omp-v11b-cross-language-holdout-protocol.json)
contains source and wheel hashes. The tool is exposed only when the objective
describes a duplicated block; ordinary edits retain the v6 prompt and tools.
The current v11c wheel added a strict ambiguity refusal and passed a
[six-platform gate](audits/2026-09-23-guarded-v11c-matrix-summary.json) and
[installed model smoke](audits/2026-09-23-v11c-model-smoke.json). These are
focused operation results, not evidence that duplicate repairs dominate the
actual workload.

The current v12 wheel adds a hash-only starting context for that strict
duplicate-block operation. The model can pass the parent-calculated SHA-256
and the literal in the objective directly to the local transformation; no
source bytes are embedded in the prompt and the operation still verifies the
hash, exactly two starting lines and equal adjacent blocks before writing.
In a [fresh three-task Go/TypeScript holdout](audits/2026-09-23-omp-v12-hash-holdout-results.json)
under a [frozen protocol](audits/2026-09-23-omp-v12-hash-holdout-protocol.json),
both arms passed 3/3 exact Docker verification. Stratum used 9,005 versus
62,036 logical tokens (**85.5% fewer**), $0.000846 versus $0.003083
estimated provider cost (**72.5% lower**) and 30.5 versus 61.1 seconds
(**50.1% faster**). All three Stratum tasks took one guarded tool call and
two provider turns. The [v12 six-platform gate](audits/2026-09-23-guarded-v12-matrix-summary.json)
passed 1,194/1,194 tests and six wheel smokes. This validates the hash-only
approach for a specific deterministic operation, while the broader token
target still requires a representative persistent, multi-file workload.

The current wheel also ran a [new five-turn persistent mixed edit
session](audits/2026-09-23-omp-v12-persistent-mixed-results.json) under a
[frozen protocol](audits/2026-09-23-omp-v12-persistent-mixed-protocol.json).
The five previously unused external easy/medium tasks edited distinct files
in one evolving repository. A corrected grader checked each target edit
independently of earlier outcomes and reported cumulative full-repo state
separately. Both ordinary OMP RPC and Stratum passed **5/5 target edits and
5/5 cumulative states**; OMP retained its first user turn throughout.
Stratum used 38,486 versus 86,043 logical tokens (**55.3% fewer**),
$0.003552 versus $0.004231 estimated provider cost (**16.0% lower**), and
97.4 versus 50.8 seconds (**91.7% slower**). Provider turns were 19 versus
16. This is independent evidence of the token target in one persistent
coding segment, and direct evidence that latency remains a major product
weakness on short edits. It still covers separate single-file turns, not
coupled multi-file repair or the entire historical workload.

To reduce the extra read turn on small exact-snippet edits, v13b supplied only
the SHA-256 of one writable file when the objective included explicit fenced
old/new text and the file was at most 8 KB. The agent retained exact,
version-guarded edit tools and could still inspect source after rejection.
A [six-task untouched three-arm holdout](audits/2026-09-23-omp-v13b-exact-three-arm-results.json)
under a [frozen protocol](audits/2026-09-23-omp-v13b-exact-three-arm-protocol.json)
passed **6/6 exact** for OMP, installed v12 and installed v13b. V13b used
29,364 tokens versus 40,476 for v12 (**27.5% fewer**) and 89,140 for OMP
(**67.1% fewer**); wall time was 84.6 versus 99.7 and 133.8 seconds
(**15.2%** and **36.8% faster**). An escaped Unicode literal caused one v13b
task to reread and retry, taking 10,815 tokens and 23.3 seconds. Current
v13c routes such literals through the original source-reading path; an
[installed model route smoke](audits/2026-09-23-v13c-route-smoke.json) passed
that task in 4,561 tokens and 11.4 seconds and passed a normal exact task
through one guarded batch edit. The [v13c six-platform gate](audits/2026-09-23-guarded-v13c-matrix-summary.json)
passed 1,194/1,194 tests and six wheel smokes. The six-task result applies to
small, explicit text changes, not all coding requests.

The v14 small multi-file source prefetch passed a reused transcript repair
development task at 9,947 tokens and 16.5 seconds, but failed a
[new independent SSE two-file holdout](audits/2026-09-23-omp-v14-sse-holdout-results.json)
under its [frozen protocol](audits/2026-09-23-omp-v14-sse-holdout-protocol.json).
On that holdout, v14 used 17,480 tokens and 77.7 seconds, v13c used 12,264
tokens and 72.2 seconds, and OMP reached its 180-second limit. None passed
the public and hidden Go tests. V14 was not promoted. This failure exposed a
separate repair-loop bug: structured JUnit failures were saved but omitted
from subsequent agent prompts, and Docker command cases gave only a generic
output mismatch. V13e now passes bounded, explicitly untrusted test diagnostics
to each repair attempt. Its [reused transcript development run](audits/2026-09-23-v13e-transcript-feedback-development.json)
passed the hidden grader in one round with 11,440 tokens and 24.7 seconds,
compared with historical v6 at 16,750 tokens and 38.4 seconds. This is
development evidence, not an independent saving. A harder
[SSE feedback rerun](audits/2026-09-23-v13e-sse-feedback-development.json)
timed out on its first GLM call, so broad multi-file quality remains unproven. The
[v13e six-platform gate](audits/2026-09-23-guarded-v13e-matrix-summary.json)
passed 1,200/1,200 tests and six wheel smokes.

A later [fresh paired multi-file utility holdout](audits/2026-09-23-omp-v13e-multifile-utils-results.json)
used two OMP source modules with seeded JSON ordering and binary-header
regressions, frozen before either model arm under this
[protocol](audits/2026-09-23-omp-v13e-multifile-utils-protocol.json). Both
ordinary OMP and the installed v13e product passed the public and hidden
Bun checks while preserving protected files. V13e used **7,427 versus 17,832
logical tokens (58.3% fewer)** and estimated provider cost $0.000841 versus
$0.001292 (34.9% lower), but **28.3 versus 16.5 seconds (71.1% slower)**.
The parent Docker checks took less than one second in the Stratum run; most
latency was inside its model call. A [later v14 replay](audits/2026-09-23-v14-utils-development.json)
passed with 6,777 tokens and 26.3 seconds, only a small gain on the reused
task. Broad v14 prefetch remains unpromoted because the independent SSE
holdout failed.

A separate [two-task frozen comparison](audits/2026-09-23-omp-v15-stable-system-results.json)
tested moving task-specific writable paths from the system prompt into the
user prompt, to make the system prefix reusable. Under its
[protocol](audits/2026-09-23-omp-v15-stable-system-protocol.json), all six
task arms passed public and hidden checks. Ordinary OMP used 35,393 tokens
and 33.9 seconds; current v13e used **10,506 tokens and 29.5 seconds**
(70.3% fewer and 12.9% faster); v15 used **13,424 tokens and 35.0 seconds**.
V15 had more cache reads but needed an extra provider turn and two extra edit
calls on one task, outweighing any cache benefit. The stable-system variant
was not promoted.

A [four-task real OMP commit replay](audits/2026-09-23-omp-real-commit-replay-results.json)
used source snapshots from before genuine bugfix commits under a
[frozen protocol](audits/2026-09-23-omp-real-commit-replay-protocol.json).
The strict original-commit byte grader passed 1/4 for OMP and 2/4 for
Stratum. All attempts used 239,110 versus 90,306 tokens and 176.9 versus
155.0 seconds, respectively, but those totals **do not establish a
quality-preserving saving**. The [patch review](audits/2026-09-23-omp-real-commit-replay-review.json)
verified that OMP's first miss was only set ordering, and found that both
prefix/suffix marker changes on the third task passed
[ten historical session tests](audits/2026-09-23-omp-session-integration-replay.json), and identified
an abort-semantics risk in Stratum's large two-file patch. A subsequent
[historical LSP integration replay](audits/2026-09-23-omp-lsp-integration-replay.json)
ran all 122 LSP regression tests with each generated TypeScript candidate:
OMP passed 122/122, current v13e Stratum passed 120/122 with two caller-abort
failures, and experimental v16 passed 122/122. The paired Python file was not
behavior tested, and v16 reused the task, so neither the strict result nor the
global claim changes. The
large-file segment therefore remains a product quality gap despite lower
token usage.

V16 adds at most four objective-related import lines to large-file excerpts,
with a 1,500-byte cap, and asks the coding agent to prefer an existing helper
when suitable. Its first replay on the prior LSP abort task passed all 122
TypeScript regression tests with **63,480 tokens in 72.6 seconds**, versus
v13e's **31,251 tokens in 51.5 seconds** and 120/122 tests; OMP passed
122/122 with **139,069 tokens in 84.4 seconds**. This was development reuse,
and the Python side was not behavior tested. A separate
[frozen two-file LSP refresh holdout](audits/2026-09-23-omp-v16-lsp-refresh-holdout-results.json)
had a historical pre-fix 121/122 and after-fix 122/122 test result. OMP used
449,703 tokens in 168.1 seconds but failed the regression (121/122). V13e
passed 122/122 with 122,912 tokens in 120.6 seconds; v16 passed 122/122 with
105,873 tokens in 101.4 seconds. Against the passing v13e arm, v16 used 13.9%
fewer tokens and 15.9% less time on this task. OMP's failed outcome makes its
large token total unsuitable as a quality-preserving denominator. The product
script now matches the tested v16 variant, and its
[six-platform installed-wheel gate](audits/2026-09-23-guarded-v16-matrix-summary.json)
passed 1,200/1,200 tests and six wheel smokes. The global goal remains open.

A subsequent [fresh five-turn persistent mixed-edit session](audits/2026-09-23-omp-v16-persistent-mixed-summary.json)
selected previously unused easy and medium TypeScript fixtures under a
[frozen protocol](audits/2026-09-23-omp-v16-persistent-mixed-protocol.json).
Both one-session OMP and five installed-wheel Stratum runs passed 5/5 exact
edits and the cumulative final repository check. OMP reported 154,534 logical
tokens, estimated $0.00651, and 123.1 seconds; Stratum reported 42,665
logical tokens, estimated $0.00393, and 133.5 seconds. Thus Stratum used
**72.4% fewer logical tokens** and **39.7% less estimated cost**, but took
**8.4% longer**. Cache-read tokens fell 81.3%; uncached input plus output
tokens rose 42.9%, reflecting repeated fresh session prefixes. This is a
meaningful session-level result, but the fixtures are single-file edits and do
not represent the full OMP workload or prove the global goal.

A [two-task 12 KB direct-hash experiment](audits/2026-09-23-omp-v17-direct-exact-pair-results.json)
used previously unused exact old/new edit fixtures. Both current v16 and the
experimental v17 passed 2/2 exact grades. The v16 arms used 14,145 tokens in
28.4 seconds; v17 used 12,786 tokens in 27.7 seconds. One task improved while
the other regressed slightly, so this small, mixed result did not justify
promoting the higher threshold. V16 remained the installed product route at
that stage.

A [four-task stable-prefix experiment](audits/2026-09-23-omp-v18-stable-prefix-pair-results.json)
moved the dynamic writable path to the end of the system instruction to seek
more prompt-cache reuse. Both v16 and v18 passed 4/4 exact edits, but v18 used
20,511 versus 16,926 logical tokens, 7,391 versus 6,814 uncached input plus
output tokens, and 54.6 versus 37.8 seconds. It needed one extra provider
turn and was not promoted. Merely moving the path in the prompt did not solve
the fresh-session overhead.

V19b adds a conservative local compiler for complete fenced old/new
replacements in one writable file. Every old block must match exactly once;
all blocks must be nonoverlapping, and a separate requirement disables this
route. The original source stays untouched while the parent-owned verifier
checks the candidate. A failed verdict restores the candidate source and
falls back to the model. In a
[frozen ten-turn persistent exact-edit session](audits/2026-09-23-omp-v19-persistent-exact-summary.json),
all ten previously unused syntactically eligible fixtures were selected
without checking their expected bytes. Both OMP and Stratum passed 10/10 exact
edits and final cumulative state. OMP used 197,047 logical tokens in 157.2
seconds; Stratum used **zero model tokens in 12.4 seconds**. This is a 100%
token reduction and 92.1% time reduction **for this narrow exact-edit class**,
not a project-wide saving. The tested v19 wheel preceded a final guard that
skips local compilation when separate requirements exist or output exceeds
the file limit; those guards do not activate for these ten tasks. The exact
[v19b installed wheel](audits/2026-09-23-guarded-v19b-matrix-summary.json)
passed 1,224/1,224 tests and six wheel smokes, and its
[installed TypeScript smoke](audits/2026-09-23-guarded-v19b-installed-exact-smoke.json)
confirmed both the zero-model path and real GLM fallback. Mixed, multi-file,
and underspecified tasks still need a representative paired global evaluation.

A privacy-preserving [prompt-syntax census](audits/2026-09-23-omp-exact-prompt-census.json)
found **zero** syntactically eligible exact-edit prompts among 2,510 user turns
in 552 local project sessions. It does not test source uniqueness, so this is
an upper bound under the current strict syntax. The exact-edit win therefore
would not have reduced tokens in that historical sample. A separate
[tool-result size census](audits/2026-09-23-omp-tool-result-census.json)
counted 113.3 million characters of tool-result text in the local project
sample; `read` and `grep` contributed 86.5 million (76.4%). Character counts
are not token counts or savings, but they identify a larger context surface
than explicit patch prompts. The next intervention must compress or avoid
repeated source results without causing extra model calls or losing required
evidence; the earlier history-elision hook did not meet that bar.
Only 325,049 characters (about 0.38%) of `read`/`grep` results over 512
characters were exact duplicates within the same session. A simple hash
reference for repeated identical tool results therefore has little headroom;
the larger issue is distinct source output retained across later model turns.
The [arithmetic context-cap headroom](audits/2026-09-23-omp-context-headroom.json)
shows that observed cache-read counts above 96,000 per provider turn total
59.1% of all reported logical tokens. This is **not** an achievable saving:
it assumes no extra calls, no cache disruption, and no lost task facts.
Historical project logs contain only 53 compaction events across 553 sessions,
so an earlier but quality-preserving context policy is a plausible research
direction. Its result must be measured with paired long coding sessions and
fact-recall tasks before changing the product.

A [frozen 21-turn native OMP compaction pair](audits/2026-09-23-omp-native-compaction-pair-summary.json)
tested that direction with 18 synthetic source reads and three late recall
questions. Both arms answered 21/21 correctly. Setting OMP's native `shake`
threshold to 30,000 tokens caused four early compactions and reduced reported
logical tokens from 1,267,620 to 889,474 (**29.8%**). It also raised uncached
input plus output by **220.9%**, estimated provider cost from $0.04530 to
$0.04948 (**9.2%**), and summed turn time from 169.9 to 185.4 seconds
(**9.1%**). The early arm needed 20 `read` calls versus 18; default OMP kept
the late facts available without rereading. The native setting therefore
does not satisfy the goal of lower tokens together with preserved cost and
speed. This authored read-only session is not representative coding work.

A separate [frozen eight-turn structural edit session](audits/2026-09-23-omp-v20-persistent-structural-summary.json)
used eight previously unused medium TypeScript benchmark fixtures and the
installed v19b wheel. Both OMP and Stratum passed **8/8** exact file edits and
the cumulative repository check. Stratum used 65,100 versus 165,865 logical
tokens (**60.75% fewer**) and $0.00658 versus $0.00813 estimated provider
cost (**19.13% lower**). It took 177.9 versus 129.2 seconds (**37.76% slower**),
with 30 versus 26 provider turns and 21 versus 18 tool calls. Uncached input
plus output rose 63.25%. The token target holds for this structural segment,
but the requested speed gain does not; this single-file benchmark still
cannot establish the global workload target.

The [v21 read-cap development pair](audits/2026-09-23-omp-v21-read-cap-dev.json)
raised the guarded agent's small-file `source_read` limit from 8 KB to 12 KB
on two previously measured 10 KB structural edits. Both variants passed 2/2.
The larger cap removed one tool/model turn per task, but total time barely
changed (27.66 versus 27.83 seconds) while tokens rose from 13,725 to 21,117
and estimated cost from $0.00130 to $0.00220. It was not promoted.

A line-targeted large-file `source_read` response then passed two reused
development edits while using 11,712 versus 13,585 tokens and 24.07 versus
32.16 seconds; the [development receipt](audits/2026-09-23-omp-v22-targeted-read-dev.json)
is encouraging but small. In a [two-task previously unused holdout](audits/2026-09-23-omp-v22-targeted-read-holdout.json),
both variants passed 2/2, but the new arm never called `source_read`, the
changed tool. Its small apparent advantage is therefore **not causal evidence**
for the change. The feature remains experimental; it has not replaced the
8 KB product behavior.

A [21-turn OMP session-reset pair](audits/2026-09-23-omp-turn-reset-pair-summary.json)
reused the authored read-only source questions from the native-compaction
study. Each arm kept one OMP process; the reset arm called `new_session`
before each later user turn. Both answered 21/21, including three late
questions that named the earlier file and could be reread. Reset used 250,785
versus 1,267,535 logical tokens (**80.21% fewer**), $0.01531 versus $0.04528
estimated cost (**66.18% lower**) and 168.6 versus 206.7 seconds (**18.4%
faster**), with 21 versus 18 file reads. This is a development reuse of
independent read-only turns. It does **not** show that blind resets preserve
implicit memory or dependent coding state. A useful product policy must
identify safe task boundaries and persist essential facts for later turns.

The follow-up [eight-turn OMP structural edit reset pair](audits/2026-09-23-omp-turn-reset-structural-summary.json)
reused the independent coding tasks from v20 with full OMP tools and exact
file grading. Both persistent and reset arms passed only **7/8**; each missed
the same third edit, so neither has an all-pass quality result. Reset used
172,594 versus 159,651 tokens (**8.1% more**), $0.00974 versus $0.00795
estimated cost (**22.4% more**), and 212.0 versus 92.4 seconds (**129.4%
slower**). A reset turn took 92.7 seconds and 53,900 tokens across nine model
turns, versus 11.0 seconds and three turns in the persistent arm for that
edit. Reset also made more tool calls (30 versus 17). This falsifies blind
per-turn reset as a general coding policy even on independent files.

A privacy-preserving [user-turn tool-profile census](audits/2026-09-23-omp-turn-profile-census.json)
attributed 9.99 billion logical tokens to user turns in 551 local project
sessions. Turns using only source-read tools accounted for **0.27%** of those
tokens; turns that used `bash`, `edit`, `write` or another command/edit tool
accounted for **95.92%**. The top ten sessions were even more concentrated in
command/edit turns (**97.36%**). A read-only tool profile is not proof that a
turn is independent, and commands may include read-only work. Still, the
observed mix rules out safe reset of obvious source-only user turns as the
main path to a 50–60% global reduction. The intervention must improve long,
command-heavy coding work while preserving task state and verification.

An experimental [immediate tool-result virtualization hook](../integrations/omp-result-virtualize-dev.ts)
archives large `read` results in process memory at the tool boundary, returns
objective-selected exact lines, and registers a bounded expansion tool. It
does not rewrite older messages. In a [controlled two-edit coding probe](audits/2026-09-23-omp-result-virtualize-coding-probe-summary.json)
where both OMP arms were required to read ~25.7 KB source results, both made
2/2 exact edits with six model and four tool calls. The hook reduced visible
read text from 51,513 to 4,793 characters and logical tokens from 38,463 to
18,593 (**51.66% fewer**); estimated provider cost fell **61.87%**, while
summed time was essentially unchanged (29.95 versus 30.00 seconds). The
earlier [two-task natural benchmark development pair](audits/2026-09-23-omp-result-virtualize-dev-results.json)
did not exercise a large `read` result, so it cannot validate the hook.
These authored probes establish the mechanism, not its frequency, recall
quality, or aggregate gain in normal command-heavy coding. The in-memory
archive is experimental and has no persistent-session guarantee.

In a [21-turn persistent read-and-recall development pair](audits/2026-09-23-omp-result-virtualize-long-pair-summary.json),
both ordinary OMP and the first hook passed 21/21. The hook used **59.67%
fewer** logical tokens and **58.76% less** estimated provider cost, but was
**17.69% slower** (143.5 versus 122.0 seconds). All three late recall
questions triggered extra reads because facts outside the earlier selected
lines were missing from model context. This is the same authored read-only
workload used in earlier context experiments. The next hook revision retains
compact declaration lines to test whether it can preserve those facts without
inflating context.

The declaration-preserving [v2 pair](audits/2026-09-23-omp-result-virtualize-long-v2-pair-summary.json)
passed all **21/21** in both arms and eliminated the three late rereads.
Virtualized OMP used 465,479 versus 1,268,641 logical tokens (**63.31%
fewer**), $0.01613 versus $0.04483 estimated provider cost (**64.03%
lower**), and 115.7 versus 132.7 seconds (**12.75% faster**). Uncached input
plus output fell **70.69%**; both arms used 39 provider turns and 18 tool
calls. The only hook change from v1 was a general preference for compact
source declarations and explicit line-number hints. The result remains a
reused authored read-only development workload. It is strong mechanism
evidence, not a representative global coding result.

The 16-question source result was frozen before provider calls, after a
development set and a mixed held-out set exposed weak path discovery. Its
[protocol](audits/2026-09-23-omp-glm-prefetch-validation-pair-protocol.json)
contains the task list and source/plugin hashes. The 16 questions include 12
with a source path and four where a declaration must be discovered. Tool calls
fell from 40 to two; provider turns from 55 to 18. The matching answers and
receipts support a source-question gain, not a claim about all coding work.

The first coding pair uses entry-file prefetch. The second injects the entry
and direct local imports. The model often reread those files, duplicating
context, which made that pair slower and more token hungry. A separate system
instruction to discourage rereads reduced tokens but failed both hidden coding
graders. Thus editing prefetch and guidance are disabled by default;
`STRATUM_EDIT_PREFETCH=1` and `STRATUM_EDIT_GUIDANCE=1` are experimental only.
Combining the 16 source tasks and first four coding tasks gives 19/20 correct
in both arms and 51.2% fewer tokens, but that mix is 80% source questions. It
does **not** establish 50–60% global savings on a coding-heavy workload.

## Persistent context and invalid trials

An [eight-turn OMP RPC development session](audits/2026-09-23-omp-multiturn-rpc-results.json)
preserved the first user turn in history and scored 8/8 in every arm. Baseline
used 608,850 tokens and 143.382 s; early prefetch used 59,073 tokens and
26.389 s. Enabling `STRATUM_CONTEXT_ELIDE=1` used 52,972 tokens but raised
estimated cost and time relative to prefetch alone, because changing historical
messages reduced cache reuse. It stays disabled by default. This repeated
development set is not an independent long-context quality gate.

A further [persistent-session source-result pilot](audits/2026-09-23-omp-context-elide-pilot-results.json)
compared ordinary OMP with an optional [context hook](../integrations/omp-context-elide.ts)
that shortens old `read`/`grep`/`glob` results in checkpoint blocks, preserving
the full stored transcript and the recent results. Both arms scored 8/8 on the
same authored questions. The hook used **174,468 versus 156,645** total tokens
(11.38% more) and $0.006980 versus $0.006494 estimated provider cost (7.49%
more), although summed wall time fell from 64.176 to 59.986 seconds. This
small pilot had only 10 tool calls in the hook arm, so it is not a long coding
session test. It is a negative result for this configuration; the hook is not
enabled by the product and does not support a global token-saving claim.

The earlier [CLI `--continue` trial](audits/2026-09-23-omp-multiturn-context-results.json)
did not persist later turns despite returning the same session ID. It is
invalid as a context comparison. The initial broad Astra experiment indexed
answer material; its [receipt](audits/2026-09-23-omp-astra-broad-pair-results.json)
is preserved but excluded. The corrected source-only
[Astra pair](audits/2026-09-23-omp-astra-broad-pair-v2-results.json) scored
10/10 in both arms while Stratum used 27.2% more tokens. None of these failed
or invalid runs is pooled into the 16-question result.

An alternative OpenCode `codex-delegate/gpt-6-sol` coding probe remains
invalid. The first attempt ran from the wrong workspace; in a second attempt
with explicit `--dir`, the delegate read the task files but its writes to the
isolated candidate were rejected. The single completed off-arm call used
262,587 reported tokens without changing a file; the in-progress on arm was
stopped. Both raw attempts are retained in the
[first](audits/2026-09-23-opencode-sol-coding-pair-results.json) and
[second](audits/2026-09-23-opencode-sol-coding-pair-v2-results.json) receipts.
They cannot support a paired saving or coding quality claim.

## Mechanism and current limit

A privacy-preserving [local OMP session census](audits/2026-09-23-omp-local-session-census.json)
now gives a more realistic direction for the next benchmark. The
[reproducible counter](../evals/omp_session_census.py) inspected 590 local
session logs without retaining prompt or file contents. After excluding
Stratum evaluation directories, temporary workspaces and sessions outside
`~/projects/proofofworks`, 552 project sessions contained 2,510 user turns,
45,948 provider turns and 10.03 billion OMP-reported logical tokens. Cache
reads accounted for 97.65% of those tokens. The ten largest sessions accounted
for 65.12% of the logical total. OMP's estimated provider cost was $1,433.24,
of which $1,153.54 (80.5%) was attributed to cache reads. These are estimates,
not a billing reconciliation. At least 296 sessions used `edit` or `write`,
and 232 used `bash`. This is a local convenience sample with possible historical
experiments, not a production population or an on/off product measurement.

The distribution changes the evaluation priority: short source questions alone
cannot establish a global saving. A credible next gate must include persistent,
tool-using coding sessions and report logical tokens, uncached tokens, estimated
cost, latency and verified task outcomes separately. The large cache share
means a logical-token reduction can overstate money saved. The current
tool-free coding path also covers fewer task types than the historical
workload, so the general SDK coding runner needs an isolated candidate and
parent-owned verification before being treated as product behavior.

The main saving is avoiding model turns spent finding source. Gzip, Base64 or
hashing source into the prompt would still consume tokens and force the model
to reconstruct or fetch it. Hashes are useful as local references to indexed
bytes; exact excerpts are sent only when relevant. Prompt caching can reduce
billed cost and latency but cached bytes remain in the context and in the
reported logical-token total. Destructive history rewriting can cost more by
breaking a cached prefix.

The project-wide goal of 50–60% fewer total tokens at unchanged verified
outcome remains **open**. Source lookup meets it on the frozen validation set;
guarded coding meets it on one eight-task external single-file holdout and one
five-turn persistent edit session, while the first multi-file repair pilot
reached 48.8%. Before claiming a product-wide percentage, freeze a workload
mix that reflects actual use, run both arms with the same tools and grader,
count all attempts, and require the target in each important task segment.
