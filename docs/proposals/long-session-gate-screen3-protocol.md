# Long-Session Gate — confirmatory SCREEN 3 protocol

Status: RULES FIXED 2026-09-25. Versions 1 and 2 were fixed before any screen-3 candidate was mined; version 3 amends them after mining and before sealing. It supersedes the [draft](long-session-gate-screen3-protocol-draft.md), which stays as the record of what was considered.
- **Version 3 (2026-09-25, 16:14, after mining and before any sealing).**
  - **Why.** Mining under version 2 ended "not classified: incomplete selection". It formed 5 sequences from 3 repositories in 2 languages: headless ×2 (TypeScript), umwelt ×1 (Python) and ds_pi ×2 (TypeScript). x_OpenRA, liberate and llm were exhausted without a sequence, and §2 needed 6 sequences in 3 languages.
  - **What changed.** The screen runs on those 5 sequences, sealed exactly as formed, with no re-selection. The minimum and the numbers that depend on it (§2, §4, §5, §8) changed; every other rule is unchanged.
  - **Why this is not steered by results.** The coordinator decided from the miner's allowlisted counts alone. It had seen no issue text, commit or result, and no screen-3 run existed.
  - **The label.** The result is labelled a weaker test in three ways: reused repositories, 2 languages and 5 sequences. Codex reviewed version 3 before sealing (C27).
  - **A correction to version 2's status line.** It said "~15:30"; version 2 was committed at 15:02:07, and the miner started at about 15:03.
- **Version 2 (2026-09-25, 15:02, still before any mining).** Version 1 (commits `5462e63`, `e2e377b`) assumed that 1.1.0 would switch the turn budget on by default. Its §3 required a new version if the budget stayed opt-in.
  - The 1.1 DEV check (batch B4) kept it opt-in: one of its three rules failed.
  - Version 2 therefore names the treatment explicitly: 1.1.0 with `STRATUM_CTX_BUDGET=on`. That is exactly the configuration B4 tested.
  - Only §1, §3, §7 (the arm file) and §8 changed; every selection, design and decision rule is unchanged. Codex reviewed version 2 before mining (C26).
- **Choices.** The draft left four choices to the human: repositories, repeats, quality tolerance and the sleep threshold. At 11:16 CEST the human delegated them ("just make it work man, you do what you think is needed"), and at 12:20 confirmed with "do it". The coordinator (Claude) made them, and each is marked **delegated decision** below. At 12:49 the human read a summary of the four choices, including the weaker-generalization label and the reason for it, and replied "do it".
- **Review.** Codex reviewed this protocol once before mining (C24, 12:31–12:38). The transport cut off the first two outputs, so the review was run three times, and the findings are their union. It found no blocker, 5 major and 2 minor issues, all applied here: the overlap and denylist rules, pinned tooling, the treatment fixed before mining, the exact batch commands, the sleep guard for negative drift, and the report's secondary evidence.
- **After mining:** §10 and §11 are filled in before the unlock.
- **Changes:** changing a rule after mining starts is a new protocol version.

Nothing here is a result.

## 1. Question

Does Stratum 1.1.0 with its turn budget switched on (`STRATUM_CTX_BUDGET=on`, 80 turns), and otherwise its built-in defaults, use fewer total tokens than vanilla OMP in long three-issue sessions, at the quality level of §5, on sequences never used before?

**Background.**
- **Screen 2** measured R_tok 0.689. Its outcome was "quality regression", under a zero-tolerance gate that a later calibration found to have a high false-alarm rate.
- **The 1.0 release check** (DEV) showed no saving (0.90). There, as in both screens, long explorations of issues the agent could not solve decided the token sums.
- **1.1 adds a turn budget** per task against those explorations: a wrap-up note ten turns before the limit, and tool calls blocked at the limit of 80 turns. Its thresholds were fitted on DEV runs. This screen is their first held-out test.
- **The DEV check B4 kept the budget opt-in.** 1.1 with the budget on used 0.54× the tokens of earlier vanilla runs of the same sequences, at 13.0 against 14.0 issues per round.
  - Most of that gap came from sequences where the budget stopped nothing, and the controls were earlier runs.
  - One rule failed: after a block, OMP background jobs resumed the agent, and one blocked task ended 4 turns after the block, where the rule allowed 3.

**A-priori expectation.** The saving depends on how often the arms run long on the new tasks. If no issue comes within ten turns of the limit, the budget never acts, and the result reflects the 1.0 levers. Those gave 0.689 in screen 2 and no saving in the 1.0 release check.

## 2. Sequences (selection rules fixed before mining)

- **Count:** 6 sequences of 3 issues each, from at least 3 repositories in at least 3 languages. **Version 3:** the 5 sequences formed under these rules (3 repositories, 2 languages).
- **Delegated decision: commit-level reuse.** The repositories below supplied screen or DEV tasks before. Only the commits, oracles and issue texts are new, so this is a **weaker generalization test**, and the result is labelled so.
  - Stratum's DEV work saw these repositories, their base commits and their conventions.
  - Reasons: their grading environments are known to work, and no source code beyond what the human already approved for the benchmark is sent to the model provider.
  - The Go and Rust bench clones (`ds_unreal-agent`, `temp_grok-build`) contain one commit each, so Method A cannot mine them.
- **Repositories, targets and order.** All are bench clones under `ds/.bench/src/`; they are only read, and work happens in fresh clones under `ds/.bench/work/_miner-s3/`.
  1. `headless@a447219ae06d` (TypeScript, 671 non-merge commits): 2 sequences;
  2. `umwelt@23c36d92bb7d` (Python, 461): 2 sequences;
  3. `x_OpenRA@54e80dd18752` (C#, 26,046): 2 sequences. Screen 2 exhausted its 400 newest commits with 8 candidates, so its scan window here is the **800** newest.
- **Shortfall fallbacks.** Every substitution is disclosed.
  - If x_OpenRA yields fewer than 2: `liberate@6866acf3ac1c` (Rust, 34 commits, full history). It was listed as a Rust selection source in the screen-1 gate draft and has never been mined. It is tried first so that a third language survives. Then `ds_pi@7f06f9cf1626` (TypeScript), then `llm@bba5882a3669` (Python).
  - If headless or umwelt yields fewer than 2: ds_pi, then llm, then liberate.
- **Minimum.** The final set needs at least 3 repositories and 3 languages. Otherwise the screen ends as "not classified: incomplete selection", and no batch runs. **Version 3:** that is what happened. The screen then runs on the 5 formed sequences (3 repositories, 2 languages), labelled as a weaker test.
- **Method A only**, as in screen 2:
  - each issue is a historical non-merge commit that changes non-test source and tests;
  - its fix and new tests are reverted at the repository's pinned base B;
  - the hidden oracle is its tests, and the reference is its fix.
- **Validity** (checked by `verify_sequence.py`, with `check_bundles` on the sealed output):
  - every oracle fails at the base;
  - each reference fix makes its own oracle pass and leaves the others failing;
  - all three fixes together restore B's tree.

  A reference fix that fails its oracle in the grading environment is a grader defect. It is handled symmetrically before any outcome is computed.
- **Candidates:** non-merge commits reachable from B that change non-test source and extant test files, and whose non-test diff reverse-applies cleanly at B (the `scan_revertable.py` rule).
  - They are scanned newest-first by committer date.
  - The window is the 400 newest, with the 800 for x_OpenRA and the full history for liberate.
  - A repository is exhausted at the end of its list or window.
- **Sequence formation.** The rules are mechanical; screen 2's disclosed amendments are now rules.
  - **Re-walk from the top for every new sequence.** Walk the candidate list from the top and skip used or burned commits.
  - **Trial mode.** Try the new candidate first, and stop at the first failing validity check. A rejected candidate is logged with that first reason and stays available for later sequences.
  - **No skipping.** The miner never skips a valid candidate to prefer another.
  - **Closing.** A sequence closes at 3 issues, and the issue order is the order of addition.
  - **Caching and timeouts.** A trial is cached only for an identical pair of open sequence and candidate. A timeout in a deciding check may be rerun once, identically, with both outputs kept; a second timeout rejects the candidate.
  - **Final check.** A fresh full verification runs for every accepted sequence.
- **Test runners.**
  - **TypeScript:** package-level test directories count as test files. A vitest or `node --test` file that fails to load counts as an error, not a failing test. An oracle must contain an actual failing test.
  - **C#** keeps screen 2's prepared layout: `repo/`, a `bin/dotnet` shim, a task-root NuGet.Config, and offline restores from the local package cache.
- **Burned sources.** Before mining, the miner writes an inventory of every burned source, each with its sha256:
  - every `task.json`, `sequence.json` and task bundle under `ds/.bench/tasks/sealed/` and `ds/.bench/tasks/dev/`;
  - the screen-1 leftovers directory `tasks/sealed/_miner-seq-leftovers/`;
  - the screen-2 archive `tasks/sealed/_miner-seq2-leftovers.tar.zst`. Every task or sequence found in either leftovers counts as burned.
- **Denylist.** From that inventory the miner builds a machine-readable denylist with four parts:
  - the full SHA of every fix and base commit;
  - the stable patch id (`git patch-id --stable`) of every reference fix's non-test diff;
  - the test ids (file and test name) of every oracle;
  - the lines each fix changes at its base.

  A missing historical fix id is resolved from the task's evidence where possible. The Go and Rust single tasks record only the source clone's HEAD; such a task enters by its patch id and test ids. The miner hashes both the inventory and the denylist and reports both hashes.
- **Overlap.** A candidate is excluded if it overlaps burned material, which means any of:
  1. its commit is on the denylist;
  2. the stable patch id of its non-test diff equals a burned reference fix's;
  3. its oracle shares a test id with a burned oracle;
  4. at the same base B, its non-test diff changes a line that a burned fix also changes.

  No candidate proceeds with an unresolved overlap.
- **Tooling.** The miner starts from screen 2's final scripts (the DEV copies under `tasks/dev/seq2-*/evidence/scripts/`, or the leftovers). Before mining any candidate, it validates them:
  - **Python:** rebuild and verify DEV `seq-umwelt-02` with the same outcomes as its bundle;
  - **TypeScript:** rebuild and verify DEV `seq-headless-02` with the same outcomes as its bundle;
  - **C#:** rebuild and verify the DEV fix behind `cs-openra-02` (already excluded).

  If liberate is reached, the Rust path is first validated on liberate's newest candidate, which is then excluded from selection. Validation logs go to `ds/.bench/work/_miner-s3-validation/` (DEV material only).
- **Pinned tooling.** After the validations pass and before the first candidate, the miner writes a tooling manifest and reports its hash. The manifest holds the sha256 of every script and runner parser, and of every environment specification: lockfiles, requirement files and the package lists of template environments.
  - **No changes during mining,** except to fix a defect that blocks mining. The miner then logs the change and its reason, re-runs every validation, and reports the new manifest hash as a deviation.
  - **Earlier decisions stand.** Accept and reject decisions made before a change are not revisited, and every accepted sequence still gets the final full verification.
- **Not a selection criterion:** test-suite runtime, background-job use, or anything about how an arm behaves. The miner never runs an agent on a candidate.
- **Issue text** is written from user-visible behaviour, in the screen-1 and screen-2 style. It never names the fix or its files.
- **Blinding.** A subagent mines and seals the bundles under `ds/.bench/tasks/sealed/`.
  - **Its final report is allowlisted metadata only:**
    - for each sequence: id, repository, language and the SHA256SUMS hash;
    - for each repository: scanned commits, candidates and rejections by category;
    - the inventory and denylist hashes, the tooling-manifest hash (and any later one), the tooling validation outcomes and every deviation.

    No commit ids, messages, paths, issue texts or logs.
  - **The coordinator reads nothing else the miner wrote before the unlock:** no transcript, stdout, work, stage, prepared or leftover directories.
  - **Cleanup.** At the end, the miner moves its working material into `tasks/sealed/_miner-s3-leftovers/`. The prepared checkouts the runner needs stay where the runner expects them, under the same no-read rule.

## 3. Arms and treatment

- **Arms:** `vanilla` and `stratum-1_1`. RTK is not run.
- **Treatment:** the released `extension/` at tag `v1.1.0`, loaded from a checkout whose `extension/` equals that tag, with `ctx_env` `{"STRATUM_CTX_BUDGET": "on"}` and otherwise its built-in defaults. The arm file and every `extension/*.ts` sha256 go into the freeze manifest.
  - **B4 equivalence.** With this setting, 1.1.0 behaves as B4's release candidate `2023606` did: budget at 80, note at 70. The two differ only in the budget's default when the variable is unset or invalid, one warning text, comments and tests.
  - **Not the default.** The screen tests a switched-on configuration, not 1.1.0's default. If it confirms a saving, making the budget the default is a later, separate decision.
- **Fixed before mining.** Mining starts only after two things exist: B4's decision (the budget stays opt-in) and the tag `v1.1.0`.
- **Model and harness:** `zai/glm-5.3-flash` with low thinking, OMP 18.2.9, and price snapshot `config/price-snapshot-2026-09-23.json`. The harness is the one used by release batches B3 and B4, which retains oracle logs and has a sleep guard. The extension logs each P2 decision's kind in its telemetry. The harness is hashed at the freeze.

## 4. Design and capacity

- **Delegated decision: 2 repeats.** 5 sequences × 2 arms × 2 repeats = 20 runs (version 3; 24 with six).
  - Runs are strictly sequential. The arm order is shuffled per sequence by the batch seed, 5311 (§7).
  - Each sequence runs in one OMP session, with its issues back to back and no workspace reset. Each issue is graded on its snapshot and again on the final patch.
- **Caps per run:** 360 turns, 15M tokens, $2.25, 7,200 s wall and 600 s per oracle, as in screen 2. Cap hits and broken patches are ordinary failures.
- **The budget in this design.** The vanilla arm has no turn budget. The treatment's budget stops a task soon after its limit (§3), and the next issue then arrives as in any sequence.
  - The screen therefore measures the shipped product with the budget explicitly switched on.
  - It also measures a benchmark effect: a stopped issue cannot use up the sequence caps and starve later issues.
  - Real users may choose to continue a stopped task. §8 covers this.
- **Capacity:** screen 2's 24 runs took 7.43 h of runner wall time. Reserve about 8–10 h for 20 runs, including setup and grading.

## 5. Metrics and decision rules

- **Primary:** R_tok = Σ total processed tokens (stratum-1_1) / Σ (vanilla), cache reads included, over the matched sequence × repeat pairs.
  - The uncertainty comes from `metrics.paired_summary`, with each sequence as its cluster (10,000 resamples, seed 84137).
  - U = 1 + (upper end of the 95% `total_tokens` Δ% interval)/100.
- **Delegated decision: quality rule, option A.** The outcome is "quality regression" when stratum-1_1's total final-patch passes are **fewer than vanilla's minus 3**, summed over the matched pairs. That means 4 or more fewer passes over the 30 issue outcomes per arm (version 3; the margin is unchanged).
  - The draft's post hoc model estimated the false-alarm rate at 2.47% under equal quality, and detection at 82.68% for a loss of 0.2 in per-issue pass probability.
  - Those are model estimates from screen-2 issues, not guarantees on new tasks. They were computed for 6 sequences and do not apply to version 3.
  - **Version 3's denominator.** The margin stays 3. With 5 sequences it applies to 30 outcomes per arm, where 3 fewer passes is a 10% loss. If pairs drop (§6), it can apply to as few as 15 outcomes, where it is a 20% loss. The report states the denominator, and the rule is less sensitive than the six-sequence design.
  - No quality rule shows equal quality. This one fixes an acceptable regression risk.
- **Outcome classes**, checked in order; the first that holds is reported:
  1. "not classified": an incomplete batch (a missing run, or one awaiting its retry), or insufficient data (after §6 drops, fewer than max(5, N−1) of the N frozen sequences with a matched pair: with version 3's 5 sequences, all 5 must keep a matched pair);
  2. "quality regression";
  3. "confirms a ≥60% saving": U ≤ 0.40 and wall ratio < 1;
  4. "confirms a ≥30% saving": U ≤ 0.70 and wall ratio < 1;
  5. "confirms a saving": U < 1 and wall ratio < 1;
  6. "saving not confirmed".

  The wall ratio is the ratio of summed runner `wall_seconds` over the matched pairs.
- **Secondary, which cannot change the class:**
  - the cost ratio and the wall ratio's own interval;
  - uncached input plus output;
  - per-sequence ratios, and per-issue snapshot and final passes;
  - turns per issue in both arms;
  - the budget's actions per treatment issue (note, block, abort, with events outside every issue counted as unmapped);
  - the issues solved after a note, at their snapshot and on the final patch;
  - P2 decision kinds and archive read-backs from the treatment's telemetry.

  Every run and exclusion is reported.
- **Analysis script:** `evals/gate_v1/screen3_report.py` implements this section, with tests. It is hashed at the freeze.

## 6. Infrastructure, harness and sleep guard

- **Retries.** An infrastructure failure gets one retry in the same order position, as `<run>-retry1`.
  - A double failure drops the sequence × repeat pair for both arms.
  - The first valid attempt scores.
  - Cap hits, grading assertion failures and broken patches are never retried.
- **Restart.** If the chain process dies, the identical batch command may be invoked exactly once more. The driver skips completed cells and never overwrites an incomplete run directory. Any interruption is disclosed.
- **Delegated decision: sleep-guard threshold 120 s.** Every run logs wall and monotonic time plus the boot identifier before and after it.
  - If the wall and monotonic clocks drift apart by more than 120 s in either direction, or the boot changes, the attempt is recorded as infrastructure-interrupted, with its evidence kept.
  - It then counts as an infrastructure failure: it gets the one retry in the same order position, and a second interruption drops the pair. The batch continues, so no manual restart is needed.
  - The draft said the chain stops. The batch driver, tested with injected clocks, retries in place instead. The guard was fixed after C24 to catch a clock that steps backwards as well.
  - Baseline: across the 14 runs of batches B3 and B4 on this harness, the drift was at most 0.03 s, with no boot change.
- **Start rule.** After the unlock, the batch starts at the first one-minute sample whose 5-minute load average is ≤ 24 (twice the 12 CPUs). It starts 60 minutes after the unlock at the latest, whatever the load. There are no discretionary pauses or reruns.
- **Evidence checks before the unlock.**
  - **Smoke runs (§7):** each issue's oracle stdout, stderr and metadata are kept under the run directory, for the snapshot grade and for the final grade, and the treatment's telemetry starts with a `start` record that shows version 1.1.0 and its effective configuration.
  - **Telemetry from B4's release candidate `2023606`**, which with the budget on behaves as the treatment does: P2 decisions with their kinds, and the budget's events. Archive read-backs are logged when they occur. The bytes differ, and §11 records `git diff 2023606 v1.1.0 -- extension`: the default and invalid-value fallback, one warning text, comments and tests. The treatment's own smoke run (§7) must also show its `start` record with `budget: 80`.
  - A missing item blocks the unlock until it is fixed and the smoke is repeated.
- **Load.** The coordinator runs no benchmark, mining or model load of its own during the batch. The user's other sessions are not stopped. A minute-by-minute log of load, swap and free disk is reported as a covariate.

## 7. Procedure

1. Codex reviews this protocol once, and any amendment is made. Then the miner starts (§2). (Done for versions 1 and 2. Version 3 was reviewed after mining and before sealing; the miner then seals the formed sequences as formed.)
2. When mining ends, the allowlisted report goes into §10.
3. The freeze covers:
   - `screen3_report.py`, which implements §5 exactly, with its tests;
   - the treatment and arm files, the price snapshot, `runner.py`, `metrics.py`, `dev_batch.py` and the report scripts.

   These are hashed into `ds/.bench/manifests/freeze-s3.json`. The sha256 of this protocol and of the manifest go to the ContextRelay ledger and to ntfy before the unlock. Two DEV smoke runs under the freeze manifest, one per arm, check the harness end to end (§6).
4. **Unlock.**
   - Verify the sealed SHA256SUMS against §10, and build the screen manifest, whose non-task hashes must equal the freeze manifest's.
   - Run the seeded batch under the §6 start rule.
   - Produce the report without DEV flags, and publish it whatever the outcome.

**Exact commands.**
- **Where:** from `ds/stratum-s3`, a worktree detached at the freeze commit, whose `extension/` equals tag `v1.1.0`.
- **Settings:**
  - `PY=ds/stratum/.venv/bin/python`, the bench interpreter of B3 and B4;
  - `A=../.bench/config/arms` and `S=../.bench/tasks/sealed`;
  - `CAPS=(--max-turns 120 --max-tokens 5000000 --max-cost-usd 0.75 --wall-cap-seconds 2400 --oracle-cap-seconds 600 --min-free-bytes 6000000000)`. `dev_batch` multiplies these by the 3 issues of a sequence, which gives the §4 caps.
- **Treatment arm:** `stratum-1_1-s3.json`, with name `stratum`, variant `stratum-1_1`, `zai/glm-5.3-flash`, thinking `low`, `ctx_mode` `full`, `ctx_env` `{"STRATUM_CTX_BUDGET": "on"}`, and `extension_path` set to `ds/stratum-s3/extension/index.ts` with its sha256.
- **Freeze:** `$PY -m evals.gate_v1.runner freeze --task ../.bench/tasks/dev/rs-grok-build-01 --arm $A/vanilla.json --arm $A/stratum-1_1-s3.json --price ../.bench/config/price-snapshot-2026-09-23.json --order-seed 5310 --output ../.bench/manifests/freeze-s3.json`.
- **Smoke:** one vanilla run and one stratum-1_1 run of DEV `rs-grok-build-01` under `freeze-s3.json`, with batch id `s3-smoke`.
- **Unlock:** `$PY -m evals.gate_v1.runner unlock --manifest ../.bench/manifests/freeze-s3.json --protocol docs/proposals/long-session-gate-screen3-protocol.md --output ../.bench/screen/unlock-s3.json`, then `export STRATUM_SCREEN_UNLOCK=<absolute path>`.
- **Screen manifest:** `$PY -m evals.gate_v1.runner freeze --sequence $S/<id>/sequence.json`, once per §10 id in id order, then `--arm $A/vanilla.json --arm $A/stratum-1_1-s3.json --price ../.bench/config/price-snapshot-2026-09-23.json --order-seed 5311 --output ../.bench/manifests/screen-s3.json`.
- **Batch:** `$PY -m evals.gate_v1.dev_batch --screen --infra-retries 1 --manifest ../.bench/manifests/screen-s3.json --batch-id screen3-seq --repeats 2 --seed 5311 --sequence $S/<id>`, once per §10 id in id order, then `--arm $A/vanilla.json --arm $A/stratum-1_1-s3.json "${CAPS[@]}"`.
  - It runs with the default sleep threshold of 120 s.
  - `ds/.bench/handoff/screen3_chain.sh` starts it under the §6 start rule. The script keeps the host awake, logs load, swap and disk each minute, and sends ntfy notes. It is hashed at the freeze.
- **Report:** `python3 -m evals.gate_v1.screen3_report screen3-seq --json ../.bench/screen/report-s3.json`, without `--dev`.

## 8. Known limitations

- **Five sequences in two languages, from one developer's repositories** (version 3), make a screen, not a population estimate. Reusing repositories (§2) weakens independence from the DEV work that tuned Stratum, and no C#, Go or Rust sequence could be formed.
- **Method A sequences are reverted historical fixes**, not live user tasks.
- **The budget's thresholds were fitted on DEV runs.** A real user may answer a budget stop with "continue", which gives up that saving. The screen cannot measure how often users would do that.
- **The treatment is a bundle.** The screen cannot isolate a lever. The budget's actions are reported (§5) to show when it acted, not to attribute a share of the saving.
- **The treatment is not 1.1.0's default.** It switches the budget on. A confirmed saving would be a result for that configuration.
- **Single model and host.** Provider variability and machine load affect wall time, and can affect behaviour. The quality calibration is post hoc and model-dependent.

## 9. Burned material: exclusion register

Carried over from the draft's §9, which lists every screen-1, screen-2 and DEV task with its commit prefixes. The miner uses the full values (§2).
- **Since the draft, no task source was added.** Batches B2, B3 and B4, and the v3 and v3-lite pilots, ran only on DEV copies of the six screen-2 sequences.
- **Commit prefixes of the screen-2 sequences** (issue order):
  - seq2-llm-01: fc9c66313d3b, bab67026d79a, 81f710abf3f7;
  - seq2-openra-01: 43561f0c5483, 096ad0c413be, bd53aa734e78;
  - seq2-pi-01: 8c727937854b, d7951ec3624f, 58541ee7216b;
  - seq2-pi-02: fde6d778f80e, ab9e6f89b453, 0fdec07ba397;
  - seq2-umwelt-01: fb6e4179545b, f221742acd96, 2dfe9dacadfd;
  - seq2-umwelt-02: bbf5fa1f0776, 95b1a7680b89, 6120589a3768.
- **Screen 1 and DEV** (headless, umwelt, x_OpenRA, llm, ds_pi, ds_unreal-agent, temp_grok-build): as listed in the draft.

## 10. Sealed sequences (filled in after mining, before the freeze)

From the miner's two allowlisted reports: the mining report of 16:11 and the sealing report after version 3. The coordinator has read nothing else the miner wrote.

| id | repository | language | issues | sha256 of `<id>/SHA256SUMS` |
|---|---|---|---:|---|
| seq3-headless-01 | headless@a447219ae06d | TypeScript | 3 | `15917cd98d6a1e925fe4b5d23b8e7930b83a7c8c19a127c46ff30bb2ef4aa5a1` |
| seq3-headless-02 | headless@a447219ae06d | TypeScript | 3 | `446e165fcf8b29b7c81561b144cd9bb31bafea0abf127492ad586f996ab74b72` |
| seq3-pi-01 | ds_pi@7f06f9cf1626 | TypeScript | 3 | `628697e4834582690065fd9c3537be80bfa16274863ba22ca21eb971b0a2e162` |
| seq3-pi-02 | ds_pi@7f06f9cf1626 | TypeScript | 3 | `8452e8fb4406a1c0b6950d339ff773326a30189db764b09bc685a3b35f319a6a` |
| seq3-umwelt-01 | umwelt@23c36d92bb7d | Python | 3 | `f90fbb0282fb2e3e1bf2310970e6f83a4d4c9902ff6f9d31bd6367b40674912c` |

5 sequences from 3 repositories in 2 languages: 20 runs under version 3.

**Final checks.** Each sequence passed:
- a fresh full verification;
- `check_bundles`;
- a dry check of the runner's reading: the history-free workspace, and all 9 grades as expected (per issue: an empty patch fails, the issue's own reference passes, and all references pass);
- a prepared checkout at the base SHA, clean.

Two incomplete sequences stay unsealed in the leftovers: umwelt with 1 valid issue, and ds_pi with 2.

**Mining counts.** A rejection is counted once per candidate per walk. Categories not shown had 0 rejections, and no timeout re-run occurred.

| repository | commits scanned | candidates | sequences | rejections by category | unique rejected | skips burned / used | trials |
|---|---:|---:|---|---|---:|---|---:|
| headless@a447219ae06d | 400 | 61 | 2 (target) | oracle-not-failing-at-S 9, revert-conflict 4 | 8 | 0 / 3 | 16 |
| umwelt@23c36d92bb7d | 400 | 52 | 1 (exhausted) | oracle-not-failing-at-S 31, revert-conflict 26, overlap 7, no-runnable-oracle 2 | 38 | 20 / 3 | 49 |
| x_OpenRA@54e80dd18752 | 800 | 8 | 0 (exhausted) | overlap 2, oracle-not-failing-at-S 1, revert-conflict 1 | 4 | 4 / 0 | 2 |
| liberate@6866acf3ac1c (fallback) | 34 (full history) | 1 | 0 (exhausted; its only candidate was the Rust-validation commit, excluded) | none | 0 | 1 / 0 | 0 |
| ds_pi@7f06f9cf1626 (fallback) | 400 | 96 | 2 (exhausted) | revert-conflict 149, oracle-not-failing-at-S 36, ref-not-fixing-own-oracle 12, overlap 4 | 81 | 21 / 9 | 97 |
| llm@bba5882a3669 (fallback) | 181 (full history) | 11 | 0 (exhausted) | oracle-not-failing-at-S 5, revert-conflict 2, overlap 1 | 8 | 3 / 0 | 7 |

**Hashes** (sha256):
- burned-source inventory: `72d8300c66a1835d49e0d3713b5d522bf4ecb55a362ef2717eb04a339192dcfe`
- denylist: `dbdb717ab701e586b2322286f07113eb70744337ed5fec99ba44102fe52738b1`
- tooling manifest: `8f446728176c610c3b96fad8b9546073984ed748fee3af23c96c9e508e413900`. It was unchanged through mining and sealing, and no later manifest exists.

**Tooling validations, all passed and all matching the existing records:**
- Python on DEV `seq-umwelt-02`: all 21 check outcomes identical;
- TypeScript on DEV `seq-headless-02`;
- C# on the DEV fix behind `cs-openra-02`, as a one-issue sequence in the offline sandbox;
- Rust on liberate's newest candidate, which was then excluded.

Each validation ran twice, the second time with the pinned scripts, with identical outcomes.

**Deviations** (mechanical, disclosed before the unlock):
- **Mining:**
  - The headless, umwelt and x_OpenRA walks ran concurrently, each with its own state; the fallbacks ran afterwards, one at a time.
  - ds_pi used `npm ci --offline` inside the network-denying sandbox, instead of screen 2's `--prefer-offline`.
  - The miner deleted its own build intermediates in the validation directory.
  - The first run stopped before issue texts and sealing, as §2's minimum required. Version 3 then had the formed sequences sealed as formed.
- **Sealing:**
  - `runner.py` changed after mining: a coordinator commit added `screen3_report.py` to its frozen-hash list. Bundle reading and grading are unchanged, and the sealing and dry checks used the current file.
  - The work area was moved back to its original path for sealing, because the pinned scripts hardcode it, and then returned.
  - Finalization ran as two sequential chains at once (headless; then umwelt followed by ds_pi). No repository ran two verifications at once.

**Interpretations** (where the rules were silent), summarized from the miner's reports:
- **Burned leftovers:** "a task or sequence in the leftovers" means a formed sequence, including a valid issue left open at exhaustion. Trials and screens of rejected candidates are not burned.
- **Overlap rules 2–4:** measured at base B. Burned fixes from other bases are mapped to B when they reverse-apply there. Test ids are extracted statically, and patch ids cover a fix's git diff, its stored patch and its reference patch. Rule 4 excluded no candidate that the other rules had not.
- **Timeouts:** a timeout was looked for only in a deciding check's output. The re-run rule never triggered.
- **TypeScript under bun:** a test file that fails to load counts as an error, not a failing test.
- **Fallback allocation:** ds_pi was asked for 3 sequences and llm for the remaining 1.
- **Issue texts:**
  - where an oracle pins a public interface (names, options, fields, return values, messages), the text states it as expected behaviour;
  - a function the fix edits is described by its role; one text asks for an existing function to be exported under its current name;
  - no text names a fix file, an edited function or a commit, and all are at most 180 words.

**Environment:**
- **Network:** pip downloads for the umwelt and llm Python environments. npm, NuGet, cargo and bun used local caches only, offline, and nothing else went to the network. No agent or LLM ran on any candidate.
- **Disk:** the lowest free space was 64.7 GiB.
- **Wall time:** mining about 1 h 08 min (15:03–16:11) and sealing about 1 h 05 min.
- **Leftovers:** in `tasks/sealed/_miner-s3-leftovers/`, and the validation evidence in `work/_miner-s3-validation/`.

## 11. Freeze record (filled in at the freeze, before the unlock)

- **Treatment:**
  - **Code:** tag `v1.1.0`, commit `9cc3056`. The batch runs from `ds/stratum-s3`, detached at the commit that adds this record; its `extension/` equals `v1.1.0`. `extension/index.ts` has sha256 `5cfac60cdb4cfffa8146305ca4360a103e5aa1408b21e010dc8b68cd40eb59d8`.
  - **Treatment arm:** `config/arms/stratum-1_1-s3.json`, sha256 `7f02c5cf15fb2ec1887d781b5f6e7f0345e1ec2f42c83cd35a93b6cdf5002fe7`. Name `stratum`, variant `stratum-1_1`, `ctx_mode` `full`, `ctx_env` `{"STRATUM_CTX_BUDGET": "on"}`, which gives a budget limit of 80 and the note at 70.
  - **Vanilla arm:** `config/arms/vanilla.json`, sha256 `b43a553aff0a7790c0b5da7b97b7e5a3f7e043c835df6f55e155221dce955c98`.
- **B4 equivalence:** `git diff 2023606 v1.1.0 -- extension` touches 4 files:
  - `budget.ts`: the default and the invalid-value fallback are now off, and comments changed;
  - `config.ts`: one warning text;
  - `index.ts`: one comment;
  - `test/budget.test.ts`.

  With `STRATUM_CTX_BUDGET=on`, the treatment behaves as B4's release candidate did.
- **Freeze manifest:** `ds/.bench/manifests/freeze-s3.json`, sha256 `05a82dde2adcf4a12e103b341f052fcf014cfcc266289734a7cd95848db72080`. It has 25 hashed files, OMP 18.2.9 and order seed 5310, including:

  | file | sha256 |
  |---|---|
  | `runner.py` | `0cb47f85d89143ab3beba61f501f88ea9ae8174f0cdaa5091d3cdf9fa0a7afe7` |
  | `dev_batch.py` | `cc2262c4ffd0b1ea883bbcc617515c7480b131ec579749afb28ee5ad711dd8a9` |
  | `metrics.py` | `b1edc66c5976a774dc147afcc891df3b96d689a177bbfeb733c0902597acb7d1` |
  | `screen_report.py` | `0b440e969200d3776ed5a284d63382260b00993691f79fc7ae70dc0b06d2cf34` |
  | `screen3_report.py` | `f257d76ce87bf697f58f384a548bd8aa7259c5d98ea4ed81d0c5191d202216b1` |
  | price snapshot | `7552ea38002a24f1c86eee03c33c2507ea07fa586cc5feed51b51d74b28ce317` |

  It also covers both arms and every `extension/*.ts`. `screen3_report.py` is unchanged since it was first committed with the version-1 rules.
- **Chain script:** `ds/.bench/handoff/screen3_chain.sh`, sha256 `526be949cb4c241c349a57cba2073f3df4eb74deb9515667f6c89c5ed0dccfcf`, with its ntfy relay at `4330ffcad8897fc6cf40194fb6a2fa00ee767ef7df92a8f8a94ff23e5419881a`. The runner does not verify these; they are recorded here.
- **Frozen settings:**
  - quality option A (margin 3), 2 repeats, sleep guard 120 s on |drift|;
  - start rule: a 5-minute load ≤ 24, or 60 minutes after the unlock;
  - batch id `screen3-seq`; batch seed and screen-manifest order seed 5311;
  - the §10 sequences in id order.
- **Smoke** (DEV `rs-grok-build-01`, under `freeze-s3.json`, batch `s3-smoke-b`, 17:21–17:26):
  - **vanilla:** passed, 125,558 tokens, 14 turns;
  - **stratum-1_1:** passed, 145,111 tokens, 14 turns.
  - **No infrastructure error.** The treatment's telemetry `start` record shows `version: 1.1.0`, `budget: 80` and no warnings.
  - **An earlier batch failed.** `s3-smoke`, at 17:20, failed at the start in all four attempts with "Invalid prepared input". The DEV task's prepared checkout had been archived on 2026-09-24 to save disk. It was restored from its lossless archive, with its SHA256SUMS verified, and the smoke re-ran as `s3-smoke-b`.
- **Evidence checks (§6):**
  - **Smoke runs:** both kept the oracle's stdout, stderr and metadata in the run directory.
  - **Sequence runs:** in B3 and B4, each issue kept them for the snapshot grade (`grade-issue-NN/`) and the final grade (`grade-issue-NN/final/`).
  - **Telemetry:** B4's telemetry has P2 decision kinds and budget events.
- **Machine at the freeze:** 65 GiB free, 5-minute load 14.8.
- **Publication:** this protocol's sha256 and the freeze manifest's go to the ContextRelay ledger and ntfy before the unlock.
