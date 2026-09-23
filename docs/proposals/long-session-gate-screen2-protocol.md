# Long-Session Gate — confirmatory SCREEN 2 protocol (pre-registration draft)

Status: FROZEN on 2026-09-24 at 01:09 CEST, before any sealed screen-2 bundle was opened. §1–§8 were written before any screen-2 sequence was mined. §9 and §10 were filled in after mining and before the freeze, and Codex reviewed them (final check: no blockers). Changing anything after the freeze starts a new protocol version. Nothing here is a result.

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

From the miner's allowlisted final report (2026-09-24). The coordinator has read nothing else the miner wrote.

| id | repository | language | issues | sha256 of `<id>/SHA256SUMS` |
|---|---|---|---:|---|
| seq2-openra-01 | x_OpenRA@54e80dd18752 | C# | 3 | `d8a98371980ef637c43fb0cce1e9b667ade8e28d240ea89a9cf38a3fddf9f56e` |
| seq2-llm-01 | llm@bba5882a3669 | Python | 3 | `9869d57195f6285c37513de4ff145442e82fef7b17e6de4bf78899e421f8a616` |
| seq2-pi-01 | ds_pi@7f06f9cf1626 | TypeScript | 3 | `265203ba8bd89bb268a709c63443a6fb848d0d6f55d4542101e811ac3662b08f` |
| seq2-pi-02 | ds_pi@7f06f9cf1626 | TypeScript | 3 | `20b4b8721e3d0ce2ee5c94708a86afb70b7421bb08c1a73a3606a85f435b6f19` |
| seq2-umwelt-01 | umwelt@23c36d92bb7d | Python | 3 | `ebd4e84426ee1b9a0f9a2cc84f048e7a6db17fadb7ecf667fe2c50f3d3b892ae` |
| seq2-umwelt-02 | umwelt@23c36d92bb7d | Python | 3 | `7f271b2eeec48286ba0acbe84848af676e4076a453f279ece3591eba058cbf6c` |

6 sequences from 4 repositories in 3 languages (C#, TypeScript, Python), so §4 is unchanged: 24 runs.

**Mining counts** (a rejection is counted once per candidate per sequence walk, so a candidate rejected in two walks counts twice):

| repository | commits scanned | candidates | sequences | rejections by category | unique rejected | skips of used commits | trials |
|---|---:|---:|---|---|---:|---:|---:|
| x_OpenRA@54e80dd18752 | 400 | 8 | 1 (exhausted) | revert-conflict 3, oracle-not-failing-at-S 2, ref-not-fixing-own-oracle 2 | 5 | 3 | 11 |
| ds_pi@7f06f9cf1626 | 400 | 96 | 2 (target) | revert-conflict 55, oracle-not-failing-at-S 12, ref-not-fixing-own-oracle 5 | 54 | 5 | 78 |
| llm@bba5882a3669 | 181 (full history) | 11 | 1 (exhausted) | oracle-not-failing-at-S 10, revert-conflict 6 | 8 | 3 | 12 |
| umwelt@23c36d92bb7d (fallback) | 400 | 52 | 2 (target) | oracle-not-failing-at-S 22, revert-conflict 10, no-runnable-oracle 1 | 21 | 7 | 39 |

The other categories (build-failure, ref-not-independent, not-passing-at-fix-base, cumulative-failure) had 0 rejections in every repository. headless, ds_unreal-agent and temp_grok-build were not reached. The miner reports that all six sequences passed every validity check in a fresh full verification, and that `check_bundles` passed on each after its cleanup move.

**Tooling validation** (miner's report): DEV `seq-umwelt-02` rebuilt with the extended scripts with the same base commit and tree, the same reference-patch and oracle hashes, all 21 check outcomes identical, and the same accept decision in trial mode. The DEV C# fix behind `cs-openra-02` rebuilt with the same base tree, an equivalent reference patch, identical oracle fail and pass counts and base-suite result, inside the offline sandbox. That commit was excluded from selection. Both validations were re-run with the final script versions after mining (pass), plus a TypeScript result-parser check on synthetic runner outputs (pass).

**Deviations and interpretations, disclosed before the freeze:**
- **Substitution (§2 fallback):** x_OpenRA and llm each yielded 1 of 2 sequences before exhaustion; umwelt (Python) supplied both missing sequences. The language count stays at 3.
- **Selection deviations.** These depart from the §2 rules. The coordinator does not know which sequences they changed.
  - **Re-walk from the top.** §2 says the next sequence opens with the candidates that follow the last one added. The miner instead re-walked the candidate list from the top for every new sequence, so a candidate rejected for an earlier sequence could join a later one. The literal §2 rule could have produced different sequences.
  - **Wider eligibility.** The TypeScript test-file pattern also recognises package-level test directories (monorepo layout), which widens which ds_pi commits count as changing tests. The new vitest and `node --test` parsers count a test file that fails to load as an error, not a failing test (as with pytest collection errors). That rule decides the "oracle fails at the base" check for such files.
  - **Trial mode.** Trial mode runs the same checks, the new candidate first, and stops at the first failure. It gives the same accept or reject decision, but the logged rejection category is the first failing check.
  Both the §2 rules and these deviations are mechanical. None of them looks at agent behaviour, and the miner never ran an agent.
  They are frozen with this protocol as amendments to §2. The screen-2 result is therefore a result under this amended selection protocol, not under literal §2 compliance. The overnight schedule alone would not justify them; they are accepted because they are mechanical, disclosed before any sealed bundle is opened, and blind to arm behaviour.
- **Other script extensions (tooling only):**
  - A C# prepared layout: `repo/`, a `bin/dotnet` shim and a task-root NuGet.Config, with restores from the local package cache, offline.
  - Relocatable work and prepared roots.
  - No DEV-split or heaviness fields in the bundle script.
- **Interpretations:**
  - "400 scanned commits" means the 400 newest non-merge commits by committer date.
  - Issue order is the order of addition, newest first.
  - For C#, "builds" means a whole-solution Debug build at the base.
  - A trial result was reused only for an identical pair of open sequence and candidate.
- **Trial environments:** llm and umwelt trials used template virtual environments with identical pinned packages; the final builds used the full environment setup. A one-time re-run rule for trials whose deciding checks hit runner timeouts was added during mining, before ds_pi. It never triggered.
- **Network:** pip downloads for the Python environments, including the DEV validation. npm and NuGet from local caches only. No other network.
- **Cleanup:** under disk pressure, at times below 5 GB free, the miner deleted its own unmodified base clones of x_OpenRA, llm and ds_pi and the llm trial-environment template instead of moving them. The bench source clones under `ds/.bench/src/` are untouched. Everything else the miner authored, plus its six work clones, is in `tasks/sealed/_miner-seq2-leftovers/`. The DEV validation material stays in `work/_miner-seq2-validation/`, and the prepared checkouts in `prepared/seq2-*-i1`.

## 10. Freeze record (filled in at the freeze, before the unlock)

- Freeze manifest `ds/.bench/manifests/freeze-s2.json` sha256: `93071b0c625cf2a00d9c7fe800059cb4aa7f7deee80546313efc7bba00277894` (19 hashed files)
- `evals/gate_v1/screen2_report.py` sha256: `6c154afbf6ab52dc41f0323d0a0a27e98e2d64f8d54adb55dc2d11b06de8a530` · `dev_batch.py`: `86a298f72ad3ec4909fad83de6290c907689a81ed908969343a626c5376a6ffb` · `runner.py`: `6d27c77d80d18693d1f21089f32daf9185e239d801bd737a589d81df2fa3cc53`
- Treatment hashes equal to screen 1: confirmed. All 16 treatment and unchanged-harness files (`ctx/*.ts`, the vanilla and stratum-v2 arms, the price snapshot, `metrics.py`, `dev_batch.py`, `screen_report.py`) have the same sha256 as in `freeze-v1.json`. Only `runner.py` (its frozen-hash list) differs, and `screen2_report.py` is new.
- Harness smoke under `freeze-s2.json` (`ds/.bench/runs/s2-smoke-rs-grok-build-01-vanilla-r0`): passed, 210,843 tokens, with no infrastructure errors.
- Order seed: screen2-seq 5201 (fixed before any sealed run).
- **Disk:** at 00:45 on 2026-09-24, 6.6 GiB was free against the runner's 6.0 GB per-run minimum. To free space, the screen-1 run `screen1-single-rs-grok-build-02-rtk-r0` had two byte-identical 1.2 GB patch files (`agent.patch` and `issue-00.patch`, both sha256 `8380396977434260235e95529ff0289b21f155d1665490422bbe58e9937a4875`). `issue-00.patch` was replaced by a hard link to `agent.patch`, so no content changed. That left 7.7 GiB free.
- **Machine load (disclosure):** at 00:59, unrelated sessions of the user (other projects' test runs and dev servers, other agents) held the load average at about 70 on 12 CPUs, with 13.2 of 14.3 GB swap used. The coordinator does not stop other projects' processes, and runs nothing else during the screen. A minute-by-minute log of load average, swap and free disk (`ds/.bench/screen/machine-s2.log`) is reported as a descriptive covariate.
  - **Effect on the metrics.** Load does not change how tokens are counted. It slows tools and test suites in both arms, which adds noise to wall time and can push oracle runs toward their caps. It can also interact with the treatment: slower suites cost more waiting and polling turns for an agent that runs full suites and polls them. Vanilla showed that pattern in screen 1, so load can widen the token and wall differences in stratum-v2's favour. The log documents this risk but does not remove it. Arm order is randomised per sequence, and the load log cannot change the outcome class.
  - **Start rule (mechanical).** After the unlock, the batch starts at the first one-minute sample with a 5-minute load average ≤ 24 (twice the 12 CPUs), and at 03:00 CEST at the latest, whatever the load. The 03:00 deadline overrides the load threshold. The rule governs the single batch start: there are no discretionary pauses, restarts or reruns. The only re-executions are the driver's own §6 infrastructure retry and, if the chain process itself dies, one re-invocation of the same batch command, disclosed. The driver skips completed runs, keeps the plan, and never re-runs an incomplete run dir. There is no load rule between runs, because the batch driver is frozen. The start time and the load at the start are reported. The rule limits scheduling discretion; it does not remove a load bias that depends on the treatment.
- Publication: the sha256 of this file and of `freeze-s2.json` go to the ContextRelay ledger and ntfy right after the freeze, before the unlock.
