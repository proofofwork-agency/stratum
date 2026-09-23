# Claims integrity audit, 2026-09-23

**Scope.** This audit re-checks every headline claim of the paused Stratum goal against raw per-call usage data. It was run by a read-only analysis agent under coordinator Claude after the user resumed the project with the rule *"meten is weten; vervalsen van resultaten, code of onderzoek is strikt verboden"*.

**Method.** Each number was recomputed from the rawest available data: per-turn JSON, OMP agent-event JSONL and OMP process logs. Surviving temp repos were re-graded. Session files under `games/steelseed*` / `steelseed-multiplayer` were skipped unopened (172 files).

**Reproducibility.** The audit scripts and their outputs are in [`scripts/`](scripts/).

Prefixes: A = `docs/audits/2026-09-23-`; R = `.stratum/` (raw run output, gitignored).

## Verdicts

| # | Claim (as previously documented) | Evidence | Recomputed | Verdict | Caveat that was missing from the docs |
|---|---|---|---|---|---|
| 1 | v19b 5-turn mixed edit: 5/5, −72.39% tokens, −39.66% cost, +8.45% time | A`omp-v16-persistent-mixed-*`, R`omp-v16-persistent-mixed/` | Same numbers. Re-graded 5/5 both. Uncached input+output **+42.9%**. | REPRODUCED numbers; **DISCREPANCY in label** | The wheel used was **v16**, not v19b. The Stratum arm's verifier compared against the **answer key** (expected-file sha256/size, up to 2 rounds); the baseline had no oracle. Time difference not significant (Wilcoxon p=0.81). |
| 2 | v19b 8 structural edits: 8/8, −60.75% tokens, −19.13% cost, +37.76% time | A`omp-v20-persistent-structural-*`, OMP logs pids 38399–39392 | −60.75% / −19.12% / +37.76%. Uncached **+63.2%**. | **DISCREPANCY (quality)** | On turn 3 (`cli.ts`) Stratum's first round **failed** the answer-key hash and passed only after that feedback (receipts F,F,T; 9 processes for 8 turns). **Without the answer key: 7/8.** Baseline run-to-run spread exceeds the claimed time delta. |
| 3 | Exact-edit compiler 10/10 with zero model tokens | A`omp-v19-persistent-exact-*`, TS edit benchmark fixtures | 10/10, 0 tokens, 12.4 s vs 157.2 s | REPRODUCED | The prompts contain the full old and new text, so this is a string replacement, not coding. The syntax occurs in **0/1,097** non-steelseed real user turns. |
| 4 | Census: 95.92% of tokens in command/edit turns; top-10 sessions = 65.12% | A`omp-turn-profile-census.json`, A`omp-local-session-census.json` | Non-steelseed subset: 92.54% / 68.42% | **UNVERIFIABLE as stated** | **69.1% of the census tokens and 1,409 of 2,510 user turns come from steelseed sessions**, undisclosed and excluded by user rule. The "command/edit" label is near-automatic, since one user turn averages ~25 provider calls. |
| 5a | Native shake: −29.8% tokens, +9.2% cost, +9.1% time | A`omp-native-compaction-pair-*` | −29.83% / +9.23% / +9.14% | REPRODUCED | Synthetic fixture; time not significant. |
| 5b | Blind per-turn reset (read-only): −80.21% tokens | A`omp-turn-reset-pair-*` | −80.21% / −66.19% / −18.4% | REPRODUCED | Same fixture, prompt and model as #7. **Blind reset beats the Stratum virtualize hook on tokens, cost and time.** |
| 5c | Blind reset on coding: 7/8 both, +8.1% tokens, +129% time | A`omp-turn-reset-structural-*` | +8.11% / +22.41% / +129.37%; re-graded 7/8 both | REPRODUCED | One outlier turn (92.7 s) drives the time; n=1. |
| 6 | Six-platform gate 1,224/1,224; six wheel smokes | A`guarded-v19b-matrix-summary.json` + suite JSONs | "Ran 204 tests OK" ×6 | REPRODUCED (records only) | 1,224 = **204 unique tests × 6 environments**. This is not token evidence. |
| 7 | Result-virtualize V2, 21 turns: 21/21, −63.31% tokens, −64.03% cost, −12.75% time | A`omp-result-virtualize-long-v2-pair-*`, R`…/turn-NN.json` | Exact match. Uncached −70.7%. Peak context 56.6k → 18.4k. | REPRODUCED | Each fixture file is 178 filler lines plus 2 `export const` lines. The hook keeps declaration lines, which here are exactly the recall answers, and it was tuned after V1 failed on this same fixture. **Best case, not representative.** Time not significant (p=0.29). |
| 8 | Two large-file edits: 2/2, −51.66% tokens, −61.87% cost | A`omp-result-virtualize-coding-probe-*` | −51.66% / −61.86% / −0.16% | REPRODUCED | 300 filler lines; the prompt quotes the exact line; n=2. The hook version used (`cf70812…`) **no longer exists**, so the run cannot be repeated. |
| 9 | OMP Astra pair V2: Stratum 23.3% faster, +16.4% tokens | A`omp-astra-pair-v2-*` | +16.38% / +0.61% / −23.33%; 5/5 | REPRODUCED | n=5; time not significant; questions authored about Stratum's own source; plugin arm launched with `--no-tools`; index build not timed. |
| 10 | Sol factorial 48/48 | A`factorial-sol-{final,results}.json` | 48/48 rows **recorded**, **25/48 successes** | DISCREPANCY if read as quality | "48/48" means rows completed, not tasks passed. The study compares edit formats and has no vanilla baseline, so it says nothing about token reduction. |

## Accounting facts (verified)

- `totalTokens = input + output + cacheRead + cacheWrite`, with 0 mismatches. GLM reports `cacheWrite = 0` throughout. Reasoning tokens are counted once, inside output.
- Cost is OMP catalog list price, and the components sum exactly. GLM-5.3-Flash: input $0.15, cacheRead $0.03, output $0.50 per 1M. Nothing is reconciled to invoices.
- Every pair so far is one run per arm, one model (GLM-5.3-Flash, low thinking) and single-language fixtures. The decision-driving evidence (#1, #2, #3, #5c) is **TypeScript only**. There is **no Rust, C# or JS evidence**, and no competitor-class arm except native shake and blind reset.
- Real non-steelseed sessions average **172k tokens of context per call** (median 125k, p90 377k), and **97.4–97.6% of real total processed tokens is cached re-sent context**. 80% of real calls exceed the largest benchmark peak (57k).

## Consequences (binding for all future Stratum claims)

1. Claims #1, #2, #4 and #10 must not be quoted without the caveats above. #2's "8/8" is **7/8 without answer-key feedback**. #4's census is steelseed-dominated and is withdrawn as a representative workload statistic.
2. No existing result supports a global or heavy-coding token-reduction claim.
3. Gate v1 (`docs/proposals/heavy-coding-gate-v1-draft.md`) is the only path to a new claim. It requires hidden oracles never shown to any arm, identical feedback for all arms, a multi-language held-out set, and a real competitor arm (RTK v0.49.0).
4. A token win counts only if uncached input+output does not rise, cost does not rise at catalog prices, mean context fill falls, and hidden-test quality holds. In #1 and #2, total processed tokens fell 61–72% while uncached input+output **rose 43–63%**, which is the pattern this rule exists to catch.
