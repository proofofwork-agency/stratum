# v3 Stage 0 — offline findings (2026-09-24)

Status: DEV only, and offline: no model calls. Every candidate described here lives in `integrations/ctx-next/` and is **off by default**. The frozen `integrations/ctx/` (the screen treatment) is unchanged.

After screen 2 ([results](long-session-gate-screen2-results.md), outcome "quality regression"), the human asked to fine-tune what works. The plan was agreed in a Claude–Codex deliberation (ledger `a6d23571`):

1. **Stage 0: offline candidates.** Quality first.
2. **Stage 1: small live pilot.** One lever at a time; a lever is stopped on any lost issue.
3. **Stage 2: frozen v3 vs vanilla** on the burned sequences.
4. **Screen 3 on new sealed sequences,** with the quality gate checked first.

The screen-1 and screen-2 sequences are now development material. None of them can serve as held-out data again.

## Evidence the candidates respond to

- **Long sessions** (screen 2): tokens 0.689 and cost 0.769 were in stratum-v2's favour, with every sequence ≤ 1.0 and the mean prompt at 0.726. Wall time was 0.954, which is not significant.
- **The one lost issue** was seq2-umwelt-01 issue 2, in stratum-v2's repeat 0.
  - The run limited its first search to `src/` and never opened `docs/tickets/V2-048.md`, the ticket that specifies the required behaviour. The three runs that solved the issue read it.
  - No evicted output was involved.
- **Recall and checkpoints.** No stratum-v2 run read back an evicted (P2) output. Its 20 checkpoints added about 416k uncached tokens.
- **Where the tokens go.** The three issues that no run solved took 873 turns and 51.2M tokens: 55% of all tokens in screen 2, across both arms.
- **Graders.** The reference fixes of those three issues pass their oracles, so the failures are genuine ([grader check](long-session-gate-screen2-results.md#grader-validity-check)).

## Candidate 1: a pointer to written requirements in the repo card (quality)

`repo-card.ts` now detects directories that usually hold written requirements. It checks for tickets, specs, requirements, ADRs, RFCs, design notes and proposals, at the top level or one level under `docs/`, `doc/` or `documentation/`. When it finds any, the card gets one extra line:

> written requirements: docs/adr/ (34 files) · docs/tickets/ (70 files) — a task's expected behaviour may be specified here; include these when searching for its key terms.

- **Where it fires on the burned repositories:** only umwelt (`docs/adr/`, `docs/tickets/`). The x_OpenRA, llm and ds_pi cards are unchanged, so it costs nothing where it does not apply.
- **Limits:** the motivation is a single case (n = 1). A live test can only exercise it on umwelt sequences.
- **Tests:** 2 new bun tests.

## Candidate 2: P2 variants (tokens and cost), measured by replay

`evals/replay/p2replay.ts` replays the real `working-set.ts` call by call over recorded transcripts. It now also reports, per configuration:
- the committed checkpoints;
- the extra uncached tokens from cache rebuilds, Σ(B − E), where B is the affected suffix and E the evicted tokens;
- a net figure: the savings minus the rebuild cost at GLM's price ratio of 5 (uncached ÷ cached read).

New `working-set.ts` parameters, all with defaults that keep v2 exactly (4 + 3 new tests):

- **Activation gate.** `activateAtPromptTokens` / `activateAtUserTurn`: P2 may commit only once the prompt reaches a size, or once the Nth user message has arrived. The gate stays open once opened.
- **Issue boundary.** `evictAtUserBoundary` + `boundaryProtectRecent`: after a new user message, bulky results and arguments from earlier tasks need no aging. Only the last N assistant turns before that message stay protected. Their stubs say "result from an earlier task" and keep the exact archive path.

History tokens saved, as a share of the runs' real total tokens, on **vanilla** traces. The "net" column is after cache rebuilds, and ck counts the checkpoints:

| configuration | screen-1 single tasks (10 runs) | screen-1 sequences (4) | screen-2 sequences (12) |
|---|---|---|---|
| v2 as frozen | 25.3% · net 19.9% · 8 ck | 17.7% · net 13.4% · 4 ck | 39.7% · net 36.2% · 22 ck |
| gate: prompt ≥ 40k | 11.6% · net 9.0% · 3 ck | 14.0% · net 10.5% · 3 ck | 39.6% · net 36.4% · 21 ck |
| gate: prompt ≥ 60k | 4.8% · net 3.4% · 1 ck | 4.3% · net 3.1% · 1 ck | 35.3% · net 33.4% · 11 ck |
| gate: from the 2nd user message | 0.0% | 17.2% · net 12.9% · 4 ck | 29.3% · net 26.7% · 18 ck |
| issue boundary, protect 1 | 25.2% · net 19.9% · 8 ck | **22.4% · net 17.3% · 6 ck** | **41.3% · net 37.8% · 23 ck** |
| issue boundary, protect 3 | 25.2% · net 19.9% · 8 ck | 22.4% · net 17.2% · 6 ck | 40.8% · net 37.3% · 23 ck |
| fewer, bigger checkpoints (12k tokens / 25%) | 9.9% · net 7.3% · 3 ck | 6.4% · net 5.4% · 1 ck | 26.3% · net 25.0% · 7 ck |

On screen-2 vanilla traces, v2's replayed rebuild cost is about 474k extra uncached tokens. That matches the roughly 416k measured live in the stratum-v2 runs.

Replays on stratum-v2 traces give higher percentages, because those runs were already shorter, so their totals are smaller. They are used only to rank configurations. The ranking is the same.

**Reading:**
- **The activation gate is rejected.** It only removes mechanical savings, and even on single tasks P2 is net positive after rebuild costs (19.9%). Screen 1's single-task regression (1.121) therefore came from agent behaviour, such as more turns and a looping failing task, not from P2's mechanics.
- **Fewer, bigger checkpoints are rejected.** They lose about a third of the saving. The existing break-even rule already prices the rebuilds.
- **The issue boundary is kept as a small add-on:** +1.6 pp on screen-2 and +4.7 pp on screen-1 sequences, for about one extra checkpoint. It adds no benefit on single tasks.
- **P2 is close to its mechanical ceiling.** Further large savings have to come from fewer turns.

Caveat: replays are fixed-trace upper bounds. They cannot see re-reads, or any other change in behaviour, that an eviction would cause. Tokens are estimated as characters / 3.6.

## Candidate 3: a failing-tail guard (turns), offline fire points

`tail-guard.ts` was built by Codex (C12). It is opt-in (`STRATUM_CTX_TAILGUARD`) and has 13 tests.
- **What it does:** it recognises test runs and failing-test names across pytest, vitest/jest, node, cargo, go and dotnet. After K runs in a row without progress within one issue, it appends a single step-back note: re-read the task, and search the whole repository, including docs, specs and tickets, for the expected behaviour.
- **What it does not do:** it never tells the agent to stop.

Offline fire points (no injection) over 65 completed runs from both arms, both screens and DEV (`ds/.bench/analysis/tail-guard-firepoints.md`):

- **Solved issue-runs:** 0 of 107 fired, so there is no false alarm.
- **Never-solved issue-runs:** 2 of 18 fired, so recall is too low. Agents interleave passing targeted tests and change their failing sets, and each change resets the streak.
- **Reach:** the fires left 64 turns and 4.43M tokens after them. That is an upper bound on what a guard could influence, not a saving.

**Detector iteration (C13), on the same harness.** The rules compared:
- **streak:** the C12 rule, K runs in a row without progress;
- **persist:** per-test-name counts, fired when one test name has failed in K runs of the issue; a passing run of other tests does not reset it;
- **budget:** fired once the issue reaches T turns and its latest test run failed.

| rule | solved fired (of 107) | never-solved fired (of 18) | mixed fired (of 8) | never-solved turns / tokens after the fire |
|---|---:|---:|---:|---|
| streak, K=3 (C12) | 0 | 2 | 0 | 64 / 4.4M |
| persist, K=3 | 0 | 4 | 0 | 174 / 12.4M |
| persist, K=4 or 5 | 0 | 0 | 0 | — |
| budget, T=30 | 7 | 14 | 1 | 492 / 28.7M |
| budget, T=40 | 1 | 10 | 1 | 354 / 21.7M |
| budget, T=50 | 0 | 8 | 0 | 281 / 17.6M |
| **hybrid (persist K=3 or budget T=40)** | **1** | **11** | **1** | **372 / 23.4M** |

**Selected: the hybrid rule.**
- Its one solved-issue fire came one turn before that issue ended.
- It stayed the selected rule in 17 of 19 leave-one-sequence-out checks.
- It is now the default mode when `STRATUM_CTX_TAILGUARD` is on. `STRATUM_CTX_TAILGUARD_MODE=streak` keeps the C12 rule.
- The ctx-next suite passes, 72 of 72 tests.

**Limits of this result:**
- **Overfitting.** The risk is substantial: the rule was chosen on 18 never-solved issue-runs, with correlated repeats and one developer's repositories.
- **Replay inputs.** The replayed bash outputs may already be projected, so live fire points can differ.
- **What the "after the fire" column means.** It counts what a note could influence, not a saving. The note redirects the agent and never tells it to stop.

## Stage 1 proposal (live pilot, DEV)

| lever | where it can act | pilot sequences |
|---|---|---|
| requirements line in the card | umwelt only | seq2-umwelt-01, seq2-umwelt-02, DEV seq-umwelt-02 |
| issue boundary (protect 1) | every sequence | the same, plus seq2-openra-01 |
| tail guard (hybrid rule) | never-solved tails | seq2-llm-01, seq2-pi-01, seq2-umwelt-01 |

- **Comparison:** each lever against stratum-v2 as frozen, 2 repeats per sequence, run sequentially.
- **Stop rule:** a lever is dropped on any lost issue.
- **What is reported:** ratio-of-sums tokens, cost, uncached tokens, provider, tool and wall time, and the per-sequence final grades, with no exclusions.
- **Timing:** screen 2's 24 runs took about 7.4 h, so a lever on 4 sequences × 2 arms × 2 repeats is roughly 5 h.
