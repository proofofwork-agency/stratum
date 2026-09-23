# Heavy Coding Gate v1 — held-out SCREEN protocol (pre-registration draft)

Status: FROZEN 2026-09-23 14:39 CEST. Finalised with Codex (deliberation 4) and two Codex pre-freeze reviews (ledger `d5fadcda`, `98877903`); every blocking issue they raised was fixed before this freeze (the last one, shell quoting of the caps, was checked in zsh). No sealed task was opened before this freeze. Changing anything after the freeze starts a new protocol version. Nothing here is a result.

## 1. Tasks (sealed; ids and bundle hashes only)

| id | language | method | SHA256SUMS hash |
|---|---|---|---|
| ts-pi-01 | TypeScript | A | b92e03af4081d608abde1bd317d1cc12804a9ef1d13c343dd574ba79d4e59d3c |
| py-llm-01 | Python | A | 85fa6fca14561096a7dd6965395b9a51e9db1000b82c4d05444241f48047ccaf |
| rs-grok-build-02 | Rust | B | f3f9d4e29a3c8a8de4efad1bd1ff98aeece8146bcfa1e6cab461346478eafdd1 |
| cs-openra-01 | C# | A | 8727a7419d6200cec114715188bfda60dd6692397ea143d7ccd48aee17ae8e96 |
| go-unrealagent-01 | Go | B | 449b389de3bca2c2f40d21733eae412d3c37d8c1120eb0c012abc4720be23df9 |
| seq-umwelt-01 (sequence) | Python | A, reverted-fixes (3 issues) | a17fbce92a9f97aa4ce6f328fecba2094f4f9a9d13abd443556296aa9aa513c6 |
| seq-headless-01 (sequence) | TypeScript | A, reverted-fixes (3 issues) | a317984403cd45962ed5421e18d0a12478b768c31b254145132fbf6a980f6fcc |

JavaScript is **missing**. Mining found no valid JS task under the spec (meshyr, pipe2 and jbreano-kernel were assessed; logs in `ds/.bench/work/_miner-tsjs/logs/`). This is disclosed, not hidden.

## 2. Arms (identical model, tools, caps and runner; they differ only in the declared extension)

- **vanilla**: OMP 18.2.9 defaults. Tools read, write, edit, bash, grep and glob; `--no-skills`; hashline edits; read summaries on.
- **rtk**: pinned RTK v0.49.0 through the disclosed OMP bash adapter (`integrations/omp-rtk-adapter.ts`, binary sha256 `055ef1cd…`).
- **stratum-v2**: the ctx extension at the frozen hash, with the configuration chosen on DEV only (see §6).

Model: `zai/glm-5.3-flash`, thinking=low, for all arms. No Astra. Prices come from the frozen snapshot `ds/.bench/config/price-snapshot-2026-09-23.json`.

## 3. Runner and isolation (hash-frozen)

`evals/gate_v1/runner.py` with the C8 hardening:
- history-free workspace;
- neutral workspace root `/private/tmp/stratum-bench`;
- scrubbed env and isolated HOME;
- deny-by-default home sandbox;
- warm-up in a separate session, excluded from task metrics but included in reported "including warm-up" cost;
- transcripts, a timing split, and orphan-process kill (patch applied before the freeze).

The batch driver `evals/gate_v1/dev_batch.py` (seeded order, the §9 retry) and the analysis script `evals/gate_v1/screen_report.py` (§5 and §9 as code, with tests in `tests/test_screen_report.py`) are frozen with the runner. Their sha256 are in the §10 freeze record.

**No concurrent load** during the screen: no miners, builds or other benchmark runs.

## 4. Design

- **Single tasks:** 5 sealed tasks × {vanilla, rtk, stratum-v2} × 2 repeats = 30 runs.
- **Sequences:** 2 sealed sequences × {vanilla, stratum-v2} × 2 repeats.
  - RTK is left off the sequences. RTK is a bash-output compressor, not a memory layer, so no claim about stratum-v2 vs RTK on sequences is made.
- **Order:** the arm order per task is shuffled by a seeded RNG (seed fixed at freeze). Runs are strictly sequential.
- **Sequence semantics:** one OMP session per sequence; the issues are prompted back to back in that session.
  - There is **no workspace reset** between issues: the agent keeps its edits and its context. That is the long-session memory condition being tested.
  - A failed issue does not stop the sequence.
  - Each issue is graded on its end-of-issue snapshot and on the final patch.
- **Caps**, identical for all arms:
  - single tasks: 120 turns, 5M tokens, $0.75, 2,400 s wall, 600 s oracle;
  - sequences: the same per-run caps × the number of issues.

## 5. Metrics and decision rules (pre-registered; fixed at freeze)

- **Primary endpoint (single tasks):** ratio-of-sums R_tok = Σ total processed tokens (stratum-v2) / Σ (vanilla) over all sealed tasks × repeats. Total processed tokens is the sum of `totalTokens`, including cacheRead.
- **Target:** the screen **meets the 60% target** only if ALL of the following hold:
  - (1) R_tok ≤ 0.40;
  - (2) Quality: no task on which stratum-v2 passes fewer repeats than vanilla. Pass/fail comes from the hidden oracle only.
  - (3) Recomputed cost ratio-of-sums ≤ 1.00.
  - (4) Wall-time ratio-of-sums < 1.00. Wall time is the runner's `wall_seconds`: the run's wall clock minus the warm-up, so workspace preparation, the agent session and hidden-oracle grading.
- **Outcome classes** (reported whichever happens, checked in this order):
  - "not classified: incomplete batch", when a planned cell has no run at all; the batch is resumed before anything is claimed;
  - "quality regression" (fails (2), regardless of tokens);
  - "meets target";
  - "reduction below target" (0.40 < R_tok < 1 with quality, cost and wall held);
  - "reduction, but the cost or wall co-gate failed" (R_tok < 1 with quality held, but (3) or (4) fails);
  - "no reduction".
- **Secondary:**
  - the same ratios vs rtk on single tasks;
  - peak and mean prompt tokens;
  - agent-session time (`model_seconds`), split into provider time, tool time and background-job wait;
  - uncached input + output.
- **Secondary endpoint (sequences, long-session memory):**
  - R_tok over sequence runs;
  - per-issue pass rate, on snapshot and final grades;
  - peak prompt;
  - prefix-cache stability from ctx telemetry.
  Sequences are reported separately and never pooled into the primary endpoint.
- **Uncertainty:** task-cluster bootstrap (10k resamples, seed 84137) 95% intervals. With 5 tasks × 2 repeats this is a **screen**, not a product proof. A general 60–80% claim needs the confirmation set (≥24 unseen tasks).
- **Reporting:** every run, including failures, retries and infrastructure errors, in a per-run table with receipts. No exclusions after unblinding beyond the infra rule in §9.

## 6. Treatment configuration (chosen on DEV only; frozen with its hash)

Decided in deliberation 4 (Claude + Codex); the DEV3 outcome is recorded below:
- **P2 working-set eviction** with the literature-backed window: protect 10, age-out 10.
  - Reasoning is cleared only before committed checkpoints; archive recovery stays available.
  - Model-aware: off for append-only (Claude-family) models, on for GLM.
  - The 6/6 window is **not** used. Its −8 pp replay estimate came from a config that also changed the horizon and the fraction, and a replay cannot see re-reads.
- **P3** command-output projection.
- **Conservative prefix slimming**, plus the **parallel-batching nudge**.
- **Repo card and test hints:** included only if the DEV3 ablation shows no harm. The rule is fixed before DEV3 runs:
  - They are kept if, on the matched ablation (stratum-v2 vs stratum-v2 without card and hints, on ts-headless-01, the slowest DEV task, 2 repeats each), they do not lower the pass count and do not raise summed wall time by more than 10%. The tolerance absorbs the run-to-run noise of n=2; the rule was written before any DEV3 run.
  - Otherwise both are switched off for the screen.
  - **DEV3 ablation outcome (2026-09-23): KEEP.** Pass count: stratum-v2 2/2, without card and hints 2/2. Summed wall time 189 s vs 965 s (ratio 0.196); tokens 370,077 vs 974,903 (ratio 0.380). Without card and hints, both runs pushed the full suite into the background and waited 240 s for it; with them, neither did. The repo card and test hints stay ON for the screen.
- DEV3 context (DEV only, one run per pair, not a screen result): over 5 language pairs R_tok 0.684, cost ratio 0.741, wall ratio 0.822, no quality regression; the DEV sequence seq-umwelt-02 had R_tok 0.877 (vanilla failed, stratum-v2 passed). Report: `ds/.bench/screen/dev3-report.json`.
- The lexical briefing stays OFF (poor localization on user-level issues).

## 7. Known limitations (disclosed up front)

- GLM run-to-run behaviour varies widely. In DEV, n=1 pairs moved ±20–58% on tokens from behaviour alone, so 2 repeats is a minimum.
- The headless repo's own tests call `sandbox-exec`, which cannot nest, so some visible tests fail inside the sandbox for all arms. The oracle runs outside the sandbox. The sealed TS task (pi tui) is not expected to hit this, but that is unverified.
- The model's bash has network egress (the OMP process needs the provider API). Transcripts are audited after the fact for network commands such as curl, wget or git clone that could reach upstream fixes.
- Method B tasks (rs-grok-build-02, go-unrealagent-01) are mutation tasks: realistic, but not historical fixes.
- **Sealing is by commitment.** The prepared checkouts of sealed tasks contain full git history. The agent's workspace is history-free, so the agent cannot see it.
  - The coordinator did not open sealed bundles, prepared dirs or work dirs.
  - While moving the sequence miner's leftovers into `tasks/sealed/_miner-seq-leftovers/`, the coordinator saw file **names** of revert patches. These are unlabelled commit ids of screened candidates, mixing DEV, held-out and rejected ones.
  - A permission prompt shown to the operator also printed six held-out commit-id prefixes.
  - No commit was looked up and no file content was read.
- The umwelt test suite calls `docker` when it is on PATH. The sandbox denies `~/.docker`, equally for all arms.
- **Parallel tool calls:** GLM-5.3-flash rarely issues several tool calls in one turn. In DEV2b that was 0–4 multi-call turns per run, with or without the parallel-batching nudge.
- **Prefix ceiling:** on 20–46-turn DEV sessions the fixed prompt prefix (system prompt, tool schemas, repo rules) is ~41% of all processed tokens (offline estimate). History-side mechanisms alone therefore cannot pass ~59% at an unchanged turn count.

## 8. Freeze and unlock procedure

1. DEV3 ends. The treatment config (§6) is fixed from DEV evidence only, and the ablation outcome is written into §6.
2. **Freeze manifest.** A DEV manifest `ds/.bench/manifests/freeze-v1.json` over one DEV task, with the arms vanilla, rtk and stratum-v2 (final). It records the sha256 of every `ctx/*.ts` file, the runner, metrics, the batch driver (`dev_batch.py`), the analysis script (`screen_report.py`), the three arms, the RTK binary and adapter, and the price snapshot. The RTK smoke run (one DEV task, hardened sandbox) runs under it.
3. The §10 freeze record is filled in. Then the sha256 of this protocol file and of the freeze manifest are published to the ContextRelay ledger and to the operator's ntfy topic, before any sealed bundle is opened. Both are timestamped external records.

All commands run from `ds/stratum` (so `../.bench` is `ds/.bench`). `A=../.bench/config/arms`, `S=../.bench/tasks/sealed`, `CAPS=(--max-turns 120 --max-tokens 5000000 --max-cost-usd 0.75 --wall-cap-seconds 2400 --oracle-cap-seconds 600 --min-free-bytes 6000000000)`, an array that is expanded as `"${CAPS[@]}"` (works in zsh and bash). The sealed task and sequence directories are named by their §1 ids.

4. **Unlock:** `.venv/bin/python -m evals.gate_v1.runner unlock --manifest ../.bench/manifests/freeze-v1.json --protocol docs/proposals/heavy-coding-gate-v1-screen-protocol.md --output ../.bench/screen/unlock-v1.json`, then `export STRATUM_SCREEN_UNLOCK=<absolute path of that record>`.
   - The record binds this protocol, the freeze manifest and every non-task file it hashes, including the runner, metrics, the batch driver and the analysis script.
   - Any later change to one of them makes the runner refuse sealed inputs again.
5. **Screen manifest**, created only after the unlock: `.venv/bin/python -m evals.gate_v1.runner freeze --task $S/ts-pi-01 --task $S/py-llm-01 --task $S/rs-grok-build-02 --task $S/cs-openra-01 --task $S/go-unrealagent-01 --sequence $S/seq-umwelt-01/sequence.json --sequence $S/seq-headless-01/sequence.json --arm $A/vanilla.json --arm $A/rtk.json --arm $A/stratum-v2.json --price ../.bench/config/price-snapshot-2026-09-23.json --order-seed 5101 --output ../.bench/manifests/screen-v1.json`.
   - Every non-task file hash of the freeze manifest must appear with the same value in the screen manifest. The screen manifest additionally hashes the sealed task bundles and the two `sequence.json` files, which the freeze manifest does not have.
6. **Screen batches**, strictly sequential, with no concurrent load (`runner freeze` takes a `sequence.json` path, `dev_batch --sequence` takes the sequence directory):
   - `.venv/bin/python -m evals.gate_v1.dev_batch --screen --infra-retries 1 --manifest ../.bench/manifests/screen-v1.json --batch-id screen1-single --repeats 2 --seed 5101 --task $S/ts-pi-01 --task $S/py-llm-01 --task $S/rs-grok-build-02 --task $S/cs-openra-01 --task $S/go-unrealagent-01 --arm $A/vanilla.json --arm $A/rtk.json --arm $A/stratum-v2.json "${CAPS[@]}"`
   - then `.venv/bin/python -m evals.gate_v1.dev_batch --screen --infra-retries 1 --manifest ../.bench/manifests/screen-v1.json --batch-id screen1-seq --repeats 2 --seed 5102 --sequence $S/seq-umwelt-01 --sequence $S/seq-headless-01 --arm $A/vanilla.json --arm $A/stratum-v2.json "${CAPS[@]}"`
7. **Report:** `python3 -m evals.gate_v1.screen_report screen1-single screen1-seq --json ../.bench/screen/report-v1.json`, without `--dev`. It is published in full whatever the outcome, with the per-run receipts.

## 9. Infrastructure failures and retries

- **Infrastructure failure:** a run that dies from the provider (HTTP 5xx or a connection error before completion), the sandbox, the disk, or the runner itself.
  - Operationally, either the result's failure class is `infra_error` (a model or provider error without a cap hit, or a crash while grading), or the runner exits without writing `result.json`.
- **Retry:** such a run is retried once, immediately, in the same order position, as `<run id>-retry1` (`--infra-retries 1`). Every attempt is reported.
- **Scoring:** a cell (task × arm × repeat) is scored on its first valid attempt among the original and the retry. Any other attempt, such as a retry after a valid result or a second retry, is a protocol deviation: it is disclosed and never scored.
- **Double failure:** if the retry also fails on infrastructure, the cell is `infra-incomplete`. The whole task × repeat pair is then dropped for **all** arms (vanilla, rtk and stratum-v2) and disclosed.
- **Not infrastructure:** hitting a cap (turns, tokens, cost, wall) is a normal failure and is never retried, also when the cap's abort surfaces as a model error. The same goes for an agent that produces a broken patch.
- **Sequences:**
  - A crash while grading any issue's final patch makes the whole sequence run an infrastructure failure, even when an earlier issue failed normally.
  - A crash while grading an end-of-issue snapshot only affects the per-issue secondary. That snapshot is reported as not graded (it may be regraded from its saved patch, with disclosure), and the run is not retried.
  - An issue the agent never reached, because a cap stopped the session, is a normal failure.
- A regrade (disclosed in `regrade.json`) can correct a grader defect, but it cannot turn a capped or errored run into a pass.

## 10. Freeze record (filled in at step 3 of §8, before the unlock)

- Treatment config (§6, after DEV3): stratum-v2 = ctx extension `integrations/ctx/index.ts` (sha256 `11450574bbe36029960681004758f8d6b0224f0aa3a6ef18e876bdad72482fee`), `ctx_mode` full, `STRATUM_CTX_SLIM=1`, `STRATUM_CTX_PARALLEL=1`, `STRATUM_CTX_CARD=1`, `STRATUM_CTX_TESTHINT=1` (the ablation kept the card and hints). P2 protect 10 / age-out 10 as in `working-set.ts`.
- Freeze manifest `ds/.bench/manifests/freeze-v1.json` sha256: `0422a2ccd1811df9596758f408c5b079141290f4fb1884353ddb1fc8ad23b7c6` (21 hashed files: runner, metrics, batch driver, analysis script, the 10 `ctx/*.ts` modules, the three arms, the price snapshot, the RTK binary and adapter, and the RTK smoke task).
  - Superseded before publication: `ds/.bench/manifests/_superseded/freeze-v1-pre-review.json` (sha256 `5cc5941d91b91b5ab1a5bd3f55cd5af61478d0f6a36e6c1080bc11d4e6fd8b02`). It did not yet hash the batch driver and analysis script (Codex pre-freeze review, ledger `d5fadcda`).
- `evals/gate_v1/dev_batch.py` sha256: `86a298f72ad3ec4909fad83de6290c907689a81ed908969343a626c5376a6ffb`
- `evals/gate_v1/screen_report.py` sha256: `0b440e969200d3776ed5a284d63382260b00993691f79fc7ae70dc0b06d2cf34`
- RTK smoke under the freeze manifest (`ds/.bench/runs/rtk-smoke2-rs-grok-build-01-rtk-r0`): passed; 6 of 16 bash commands rewritten by RTK, 10 passed through, 0 adapter failures. The earlier smoke under the superseded manifest (`rtk-smoke-rs-grok-build-01-rtk-r0`) also passed, with 8 of 14 rewritten.
- Order seeds: screen1-single 5101, screen1-seq 5102 (fixed before any sealed run).
- Publication: the sha256 of this file and of the freeze manifest go to the ContextRelay ledger and the operator's ntfy topic right after this file is frozen, before the unlock. That record lives outside this file, because it carries this file's hash.
