# Stratum v3 candidates: offline measurements on DEV runs (2026-09-23)

Status: pre-build analysis. Every number below is measured offline from DEV transcripts (`ds/.bench/runs/dev2b-*`, `dev3-*`, `smoke3-*` and `rtk-smoke*`); no held-out screen run was used. These are replays: they cannot see how the model's behaviour would change, so each estimate is an upper bound to be tested live on DEV tasks after the screen.

## Where the tokens go

- **Orientation is cheap in tokens.** Before its first edit the agent spends 32% of its turns (158 of 495, 17 runs) but only 21% of its tokens (2.21M of 10.58M): early prompts are small.
- **79% of tokens are spent after the first edit,** in edit, test and fix cycles, when the history is largest.
- **Turn mix** (358 turns, 11 runs): test runs 19%, reads 18%, edits 16%, multi-call turns 13%, other bash 9%, grep 7.5%, bash searches 6%.
- **History cost by message type** (6 vanilla runs). A message costs its size times the number of later calls that re-send it:

| message type | share of history cost |
|---|---:|
| file views (`read` results) | 43.1% |
| replayed reasoning | 16.4% |
| `grep` results | 13.0% |
| edit arguments | 8.5% |
| `bash` results | 5.1% |
| `edit` results | 3.7% |
| everything else | 10.2% |

## Candidates, measured

| candidate (local work instead of model turns) | offline estimate | verdict |
|---|---|---|
| Re-run the model's last test after each edit ("auto-verify") | an edit followed by the same test command: 4 of 576 turns (0.7%) | **dropped**: GLM rarely repeats a test right after an edit |
| Drop a file view once a later read covers the same lines (no edit in between) | 0.0% of tool-result history cost | **dropped**: re-reads only happen after edits, which P2's written-view rule already covers |
| Generate the exact test command locally | 17 of 117 test commands failed to run. Most were real build errors or false positives; the real waste (a wrong interpreter, 4 times) is already fixed by the repo card's `.venv/bin/python` | **dropped** as a separate feature |
| Age out `grep`/`glob` results after 4 calls instead of 10 | naive estimate 18.4% of tool-result history cost. Replaying P2's real gates (protection, 1,200-char minimum, checkpoint economics) gives **+1.5 pp** of total tokens (18.6% → 20.1%, fixed traces); a 3/3 window gives the same | **built as an opt-in** (`searchProtectRecent`/`searchAgeOutAfter`, off by default); too small to test on its own |
| Mirror-layout test hints (`OpenRA.Test/OpenRA.Game/…`) | the C# DEV run got no hint at all; the fix makes the hint name the right test file | **built in `integrations/ctx-next`**, 47 tests pass; test live on DEV |
| Prefetch the outline of the file the agent will read next | of 54 first-time reads of a new file, 21 (39%) were named in the previous read; even a perfect pick saves at most 21 of 576 turns (3.6%), and every prefetch costs tokens | **dropped** unless a ranking beats chance by far |
| Local file localizer for the orientation phase | at most part of the 21% orientation token share; the earlier lexical briefing localized poorly | only with a new offline localization benchmark first |

## Already shown on DEV (DEV3, before the screen)

- The test hints and repo card are the strongest local-work mechanism so far. On ts-headless-01 they cut summed wall time from 965 s to 189 s and tokens by 62% (2 repeats each, both 2/2 pass), because the agent stopped backgrounding the 6-minute full suite.

## P2 replay (real eviction code, fixed traces)

`evals/replay/p2replay.ts` runs `working-set.ts` call by call over the 6 vanilla DEV transcripts (dev2b ×3, dev3-new ×2, dev3-seq ×1) and reports the history tokens saved as a share of the runs' real total tokens. Reproduce with `RUNS=<comma-separated run dirs> CONFIGS='{"v2":{}}' bun run evals/replay/p2replay.ts` (optional `WS=<path to a working-set.ts>`):

| configuration | tokens saved | checkpoints |
|---|---:|---:|
| no eviction (control) | 0.0% | 0 |
| v2 as frozen (protect 10, age-out 10) | 18.6% | 4 |
| v2 + search window 4/4 (ctx-next opt-in) | 20.1% | 4 |
| v2 + search window 3/3 | 20.1% | 4 |
| 6/6 (reference) | 23.0% | 4 |

The patched `ctx-next` with default settings reproduces the frozen v2 number exactly (1,000,621 tokens), so the opt-in does not change v2 behaviour. Conclusion: on these traces, history eviction tops out around 18–23% of total tokens. Reaching 60–80% has to come from fewer turns (test hints, orientation), not from more eviction. Codex review (ledger `0fcada26`) proposed the pre-registered DEV rule for v3: 3 paired repeats per task, no lost passes, ≥10% fewer tokens, no increase in median latency, local overhead and cache rebuilds included.
