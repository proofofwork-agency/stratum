# Long-Session Gate — confirmatory SCREEN 2 protocol (pre-registration draft)

Status: DRAFT. Written before any screen-2 sequence was mined. It is hash-frozen before any sealed screen-2 bundle is opened, and changing anything after the freeze starts a new protocol version. Nothing here is a result.

## 1. Question

Screen 1 ([results](heavy-coding-gate-v1-screen-results.md)) found no single-task reduction, but its pre-registered secondary endpoint showed R_tok 0.477 and wall ratio 0.317 in long sessions: 2 sealed three-issue sequences × 2 repeats, all issues passed in both arms. That was 4 pairs on 2 repositories. Screen 2 tests, on **new** sealed sequences from other repositories and languages, whether the **unchanged** stratum-v2 treatment reduces total tokens in long multi-issue sessions at equal quality.

A-priori expectation, from screen 1 only: the two sequences differed widely (per-sequence ratios 0.275 and 0.716), so with 6 sequences the 95% upper bound will likely sit well above the point estimate. A "≥60% saving" confirmation (upper bound ≤ 0.40) is unlikely even if the screen-1 estimate holds; the graded outcomes below are fixed now so that a weaker result is still classified honestly.

## 2. Sequences (selection rules fixed before mining)

- **Count:** 6 sequences of 3 issues each, from at least 3 repositories in at least 3 languages. Target: 2 each from the bench clones `ds/.bench/src/x_OpenRA@54e80dd18752` (C#), `ds_pi@7f06f9cf1626` (TypeScript) and `llm@bba5882a3669` (Python). The clones are only read; work happens in fresh clones under `ds/.bench/work/`. Original repos and their main branches are never touched, and nothing under `games/steelseed*` is used.
- **Method A only** (reverted historical fixes on one base, the screen-1 miner's method): each issue is a historical commit that changes non-test source and tests. Its fix and new tests are reverted at the sequence base; the hidden oracle is its tests; the reference is its fix.
- **Validity** (checked by `verify_sequence.py`): every oracle fails at the base; each reference fix makes its own oracle pass and leaves the others failing; all three fixes together restore the fix base tree.
- **No overlap:** no fix commit used by any screen-1 or DEV task, or by any sequence in `tasks/sealed/_miner-seq-leftovers/`, may be reused. A new sequence's commits must also not overlap each other.
- **Base:** every sequence of a repository uses the clone's pinned HEAD as its fix base B.
- **Candidates:** non-merge commits reachable from B that change both non-test source and tests, whose non-test diff reverse-applies cleanly at B, and whose test files still exist at B (the `scan_revertable.py` rule). They are scanned newest-first by commit date.
- **Sequence formation (greedy, no discretion):** walk the candidate list in order and add each unused candidate to the open sequence if the open sequence plus this candidate still builds and passes every validity check below. Otherwise log the candidate as rejected for that sequence, with a reason category, and try the next one. The candidate stays available for later sequences. When the open sequence has 3 issues it is closed, and the next sequence opens with the following candidates. A commit is used in at most one sequence.
- **Exhaustion:** a repository is exhausted when its candidate list runs out, or after 400 scanned commits, whichever comes first. The miner never skips a valid candidate to reach a different one.
- **Fallback:** if a repository yields fewer than 2 valid sequences, the shortfall comes from the next repository in this list, and the language count still has to be ≥ 3: `umwelt@23c36d92bb7d` (Python), `headless@a447219ae06d` (TypeScript), `ds_unreal-agent@b7c9bf1c5c2f` (Go), `temp_grok-build@a4221165824e` (Rust). Every substitution is disclosed.
- **Tooling:** the miner extends its scripts for C#, Go and Rust (test-file patterns and test commands only). Before mining any screen-2 candidate, the extended scripts must rebuild and verify the DEV sequence `seq-umwelt-02` with the same verification outcomes as its bundle. For C#, they must also build and verify one DEV C# commit, the fix behind `cs-openra-02`, which is thereby excluded from selection. Validation logs go to `ds/.bench/work/_miner-seq2-validation/` (DEV material only).
- **Not a selection criterion:** test-suite runtime, background-job use or anything about how an arm behaves. The miner never runs an agent on a candidate.
- **Issue text:** written from the user-visible behaviour (commit message and tests), without naming the fix or its files, in the screen-1 style.
- **Blinding:** a subagent mines and seals the bundles under `ds/.bench/tasks/sealed/`.
  - Its final report is allowlisted metadata only: for each sequence its id, repository, language and SHA256SUMS hash, plus per-repository counts of scanned commits and rejections by reason category. No commit ids, messages, paths, issue texts or logs.
  - The coordinator does not read the miner's transcript, stdout, work, stage or prepared directories, or anything the miner wrote, before the unlock.
  - At the end the miner moves all of its screen-2 working material (work clones, stage, configs, logs) into `ds/.bench/tasks/sealed/_miner-seq2-leftovers/`. The prepared checkouts the runner needs stay where the runner expects them and are covered by the same no-read rule.

## 3. Arms and treatment (unchanged from screen 1)

- **vanilla** and **stratum-v2**. RTK is not run (a bash-output compressor, not a memory layer), as in screen 1.
- stratum-v2 is byte-identical to screen 1: `integrations/ctx/*.ts` (index.ts sha256 `11450574…`) and arm `stratum-v2.json` with SLIM, PARALLEL, CARD and TESTHINT on. The freeze manifest must reproduce the screen-1 freeze hashes for every ctx module and both arm files.
- Model `zai/glm-5.3-flash`, thinking low, OMP 18.2.9, the same runner hardening and price snapshot. The same rule applies: no concurrent load.
- **Harness change since screen 1 (not the treatment):** the runner's frozen-hash list also covers `evals/gate_v1/screen2_report.py`; run behaviour is unchanged. The exact screen-1 frozen files are archived in `ds/.bench/screen/frozen-v1-files/`, and their SHA256SUMS match `freeze-v1.json`.

## 4. Design

- 6 sequences × {vanilla, stratum-v2} × 2 repeats = 24 runs, strictly sequential, arm order shuffled per sequence by a seeded RNG (seed fixed at freeze).
- One OMP session per sequence; issues back to back; no workspace reset; each issue graded on its snapshot and on the final patch (as in screen 1).
- Caps per run: 360 turns, 15M tokens, $2.25, 7,200 s wall, and a 600 s oracle per issue (screen-1 per-task caps × 3).

## 5. Metrics and decision rules

- **Primary:** R_tok = Σ total processed tokens (stratum-v2) / Σ (vanilla) over all matched sequence × repeat pairs, cache reads included.
- **Uncertainty:** `metrics.paired_summary` over the matched pairs with each sequence as its cluster (`task_id` = sequence id), 10k resamples, seed 84137. It returns the 95% interval of Δ% = 100·(R_tok − 1). U = 1 + (upper end of the `total_tokens` interval)/100.
- **Quality gate:** no sequence on which stratum-v2 passes fewer final-patch issues (summed over its repeats) than vanilla. A failure gives the outcome "quality regression", regardless of tokens.
- **Outcome classes** (checked in this order; the first that holds is reported):
  1. "not classified: incomplete batch" (a planned run missing or awaiting its infrastructure retry), or "not classified: insufficient data" (after §6 drops, fewer than 5 of the 6 sequences keep a matched pair);
  2. "quality regression";
  3. "confirms a ≥60% saving": U ≤ 0.40 and wall ratio < 1.00;
  4. "confirms a ≥30% saving": U ≤ 0.70 and wall ratio < 1.00;
  5. "confirms a saving": U < 1.00 and wall ratio < 1.00;
  6. "saving not confirmed".
- **Wall co-gate:** the wall ratio in classes 3–5 is the point estimate (ratio of sums of the runner's `wall_seconds` over the matched pairs). It is part of the outcome rule.
- **Secondary:** cost ratio; the wall ratio's own cluster-bootstrap interval; agent-session, provider, tool and background-wait seconds; peak and mean prompt; per-issue snapshot and final pass counts; per-sequence ratios. None of them can change the outcome class.
- **Reporting:** every run, retry and infrastructure error, with receipts; no exclusions beyond §6.

## 6. Infrastructure failures

Exactly as screen-1 protocol §9: one retry in the same order position as `<run>-retry1`; a double failure drops the sequence × repeat pair for both arms; cap hits and broken patches are normal failures.

## 7. Procedure

1. This draft is reviewed once by Codex, then the miner starts (§2).
2. Mining finishes: ids, repositories, languages and SHA256SUMS hashes go into §9. Then the analysis script is fixed: `evals/gate_v1/screen2_report.py`, which implements §5 exactly, with tests. So is the batch command.
3. Freeze manifest `freeze-s2.json`: the §3 treatment hashes plus the runner, metrics, batch driver and analysis script. The protocol and freeze-manifest sha256 go to the ContextRelay ledger and ntfy before the unlock.
4. Unlock with this protocol and `freeze-s2.json`; build the screen-2 manifest; verify the sealed SHA256SUMS against §9; run the batch; produce the report without DEV flags; publish it whatever the outcome.

Exact commands, all from `ds/stratum`, with `A=../.bench/config/arms`, `S=../.bench/tasks/sealed` and `CAPS=(--max-turns 120 --max-tokens 5000000 --max-cost-usd 0.75 --wall-cap-seconds 2400 --oracle-cap-seconds 600 --min-free-bytes 6000000000)`. `dev_batch` multiplies the per-run caps by the 3 issues of a sequence, which gives the §4 caps.
- Freeze: `.venv/bin/python -m evals.gate_v1.runner freeze --task ../.bench/tasks/dev/rs-grok-build-01 --arm $A/vanilla.json --arm $A/stratum-v2.json --price ../.bench/config/price-snapshot-2026-09-23.json --order-seed 5200 --output ../.bench/manifests/freeze-s2.json`. Every `ctx/*.ts` and `stratum-v2.json` hash in it must equal `freeze-v1.json`'s. A one-run vanilla smoke on rs-grok-build-01 under this manifest checks the harness end to end.
- Unlock: `.venv/bin/python -m evals.gate_v1.runner unlock --manifest ../.bench/manifests/freeze-s2.json --protocol docs/proposals/long-session-gate-screen2-protocol.md --output ../.bench/screen/unlock-s2.json`, then `export STRATUM_SCREEN_UNLOCK=<absolute path>`.
- Screen manifest: `.venv/bin/python -m evals.gate_v1.runner freeze --sequence $S/<id>/sequence.json` (once per §9 id) `--arm $A/vanilla.json --arm $A/stratum-v2.json --price ../.bench/config/price-snapshot-2026-09-23.json --order-seed 5201 --output ../.bench/manifests/screen-s2.json`. Every file hash of `freeze-s2.json` that is neither a task bundle nor a `sequence.json` input must reappear unchanged in it. Those are the runner, metrics, batch driver, both analysis scripts, the `ctx` modules, the arms and the price snapshot.
- Batch: `.venv/bin/python -m evals.gate_v1.dev_batch --screen --infra-retries 1 --manifest ../.bench/manifests/screen-s2.json --batch-id screen2-seq --repeats 2 --seed 5201 --sequence $S/<id>` (once per §9 id) `--arm $A/vanilla.json --arm $A/stratum-v2.json "${CAPS[@]}"`.
- Report: `python3 -m evals.gate_v1.screen2_report screen2-seq --json ../.bench/screen/report-s2.json`, without `--dev`.

## 8. Known limitations

- 6 sequences are a screen, not a population estimate. The repositories come from one developer's projects.
- Method A sequences are reverted historical fixes, and the fix bases are real commits.
- The treatment is the bundle; the screen does not isolate components.
- The disclosures of screen-1 protocol §7 apply (model network egress, GLM variance, sealing by commitment).

## 9. Sealed sequences (filled in after mining, before the freeze)

_to be filled_

## 10. Freeze record (filled in at the freeze, before the unlock)

- Freeze manifest `ds/.bench/manifests/freeze-s2.json` sha256: _to be filled_
- `evals/gate_v1/screen2_report.py` sha256: _to be filled_ · `dev_batch.py`: _to be filled_ · `runner.py`: _to be filled_
- Treatment hashes equal to screen 1 (`ctx/*.ts`, `stratum-v2.json`): _to be confirmed_
- Harness smoke under `freeze-s2.json`: _to be filled_
- Order seed: screen2-seq 5201 (fixed before any sealed run).
- Publication: the sha256 of this file and of `freeze-s2.json` go to the ContextRelay ledger and ntfy right after the freeze, before the unlock.
