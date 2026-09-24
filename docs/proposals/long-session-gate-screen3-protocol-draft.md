# Long-Session Gate — SCREEN 3 protocol draft

Status: **DRAFT (not frozen)**, 2026-09-24. This document authorizes no mining, unblinding, or confirmatory claim. Decisions marked **HUMAN CHOICE** and the pilot review must be resolved before any screen-3 candidate is mined. Changing a frozen rule later starts a new protocol version.

> **Update 2026-09-25 (still a draft).**
> - **The Stage 1 question is resolved.** The combined v3 pilot's stop rule fired, and the attribution pointed at the tail guard. A re-pilot without it matched stratum-v2 (10/18 against 10/18). See the [1.0 DEV validation](stratum-1.0-dev-validation.md).
> - **Proposed screen-3 treatment: Stratum 1.0.** That is [`extension/`](../../extension/) at tag `v1.0.0` with its built-in defaults and an empty `ctx_env`, so the screen tests what a user gets.
> - **Current defaults:** P1–P3, the batching nudge, the repo card with requirement directories, test hints and requirement hits are on. Slimming, the issue boundary, the tail guard and the briefing are off.
> - **§3's lever list below is superseded by those defaults.** It remains the record of what was considered.
> - **The three HUMAN CHOICES remain open:** repositories, quality tolerance, and repeats.
> - **Burned material (§9):** seq2-pi-02 was copied to DEV on 2026-09-24. All six screen-2 sequences are now DEV material.

## 1. Question

Screen 2's binding outcome was **“quality regression”** under its pre-registered, zero-tolerance per-sequence gate. It measured R_tok 0.689, cost ratio 0.769 and wall ratio 0.954, but did not confirm a saving at equal quality. A post hoc calibration found that the quality gate has a high modeled false-alarm rate under a simplified equal-quality model. Screen 3 asks whether a *frozen v3 bundle* reduces total tokens in long, three-issue sessions at the quality level specified below. Screen 2 remains unchanged. Screen 3 is a new confirmatory test, conditional on finishing Stage 1 and any Stage 2 development work.

## 2. Sequences and selection (rules must be frozen before mining)

- Target **at least six NEW sealed sequences**, three issues each, from at least three repositories and three languages. No sequence, fix commit, base commit, reference patch, hidden test, or issue text previously used in a screen or DEV may enter screen 3. Hash every candidate against the burned-material register in §9, including pilot DEV copies and miner leftovers. A new commit in an old repository is distinct material only if its source/test changes and oracle do not duplicate a used task; exact and overlapping commits are rejected.
- **HUMAN CHOICE — repository exclusivity conflict:** the suggested pool (`headless`, `ds_unreal-agent`, `temp_grok-build`, remaining `ds_pi` and `umwelt`) has **all** supplied screen or DEV tasks. The literal requirement “repositories never used in any screen or DEV” cannot be met with that pool. Their pinned base commits were used too. Either nominate at least three genuinely unused repositories before mining, or explicitly relax repository/base reuse while still requiring unseen, nonoverlapping fix commits and oracles. The latter is a weaker generalization test and must be labeled so in the result. No mining begins until this choice is frozen.
- If commit-level reuse is allowed, candidate order is `headless@a447219ae06d` (TypeScript), `ds_unreal-agent@b7c9bf1c5c2f` (Go), `temp_grok-build@a4221165824e` (Rust), then unused `ds_pi@7f06f9cf1626` (TypeScript) and `umwelt@23c36d92bb7d` (Python) commits. The first three were **not reached by the screen-2 miner**, but were used elsewhere in screen 1/DEV. Neither that fact nor repository identity makes their remaining commits sealed by itself. Any replacement repository/order is frozen before mining.
- Method A only: historical non-merge fix commits changing non-test source and tests, reverted at one pinned fix base. A candidate must reverse-apply cleanly; its oracle must fail at the base, pass with its own reference fix, and remain independent of the other two; all three fixes must restore the fix base tree. `verify_sequence.py` checks every condition and `check_bundles` checks the sealed output. A reference fix that fails its oracle in the grading environment is a grader defect, handled symmetrically before any outcome is computed.
- Candidate scan: the 400 newest non-merge commits by committer date, newest first, per repository, using `scan_revertable.py`; require changed non-test source and extant changed test files. **Re-walk the candidate list from the top for every new sequence**, skipping already used or burned commits; reject invalid candidates with a reason, keep them available for later sequences, and never skip a valid candidate to prefer another. An accepted sequence closes at three issues. Issue order is order of addition. Exhaustion is the end of the list or 400 scanned commits.
- **Wider TypeScript eligibility is the rule:** package-level test directories count as test files. Vitest and `node --test` test-file load/collection failures count as errors, not failed tests; an oracle must contain an actual failing test/assertion. Record these separately. Language-specific Go/Rust/C# path and runner parsers must be pinned and verified on DEV fixtures before mining, not changed during it.
- **Trial mode is the rule:** try the new candidate first, stop at the first failing validity check, and record that first reason. Cache a trial only for an identical open-sequence/candidate pair. A timeout in a deciding trial check may be rerun once, identically, with both outputs retained; a second timeout rejects it. Final full verification runs for all accepted sequences. Template environments must have the same pinned dependencies as final verification; disclose any difference.
- Selection cannot use task runtime, agent behavior, token use, treatment behavior, or a candidate's apparent ease. Issue text uses user-visible behavior without revealing the fix or file names. A separate miner seals bundles and reports only ids, repository/language, SHA256SUMS hashes, scan counts and rejection categories. The coordinator does not inspect issue texts, commits, paths, work trees, logs, prepared checkouts, or miner transcript before unlock. Remaining work moves to a sealed leftovers directory; no discretionary deletions. Any failure to meet count/diversity rules is an incomplete screen, not a license to select manually.

## 3. Arms and treatment

- Arms: `vanilla` and **the v3 configuration frozen after Stage 1 pilot (and Stage 2 if run)**. This placeholder is not a treatment definition. Before mining, record the exact arm JSON, `ctx-next/*.ts` and transitive module hashes, OMP version, model `zai/glm-5.3-flash` with low thinking, and price snapshot. No RTK arm.
- Candidate v3 levers to freeze or disable individually: `STRATUM_CTX_MODE=full` (P1/P2/P3); `STRATUM_CTX_SLIM=1`; `STRATUM_CTX_PARALLEL=1`; `STRATUM_CTX_CARD=1` (including the written-requirements line); `STRATUM_CTX_TESTHINT=1`; `STRATUM_CTX_TAILGUARD=1` with `STRATUM_CTX_TAILGUARD_MODE=hybrid` (or frozen alternative); `STRATUM_CTX_CONFIG` JSON for `evictAtUserBoundary`, `boundaryProtectRecent`, `activateAtPromptTokens`, `activateAtUserTurn` and other P2 economics. `STRATUM_CTX_BRIEFING` stays off unless DEV explicitly promotes it. List every enabled flag and value in the frozen arm; defaults are not inferred from prose.
- The pilot combines levers and uses historical controls. It is DEV, so it cannot establish each lever's effect. If any sequence loses a final issue against v2 under the pilot's stated stop rule, resolve that before freezing v3. Any further live tuning burns its tasks. Screen 3 tests the *whole frozen bundle*, not individual components.

## 4. Design and capacity

- **HUMAN CHOICE — 2 or 3 repeats.** Recommendation: **2** if the human accepts a total-pass tolerance of 3 (§5, option A): modeled false alarm 2.47% and detection 82.68% for a −0.2 per-issue loss. Three repeats cost 50% more; with option B (per-sequence tolerance 2), modeled false alarm 3.50% and detection 78.18%. A formal paired test at three repeats detects 79.24% in the same model. These are post hoc plug-in estimates from 18 Screen-2 issues, not guarantees on new tasks.
- At six sequences: 24 runs with two repeats or 36 with three. One isolated OMP session per sequence, three issues back to back, no workspace reset; each issue is graded at its snapshot and again on the final patch. Sequential runs only, arm order shuffled by a seed chosen and recorded before unlock. No concurrent benchmark, mining or model load on this host.
- Screen-2 scored runs totaled **26,740 wall seconds = 7.43 hours** for 24 runs (median 778 s, longest 2,887 s), excluding setup, grading and the restart gap. At unchanged per-run duration, 36 runs are **11.14 hours of runner wall time**; reserve approximately **9–12 hours** for 24 runs or **13–18 hours** for 36 including overhead. New tasks may differ; 600 s oracles and failures can lengthen this substantially. These are capacity estimates, not stopping rules.
- Per-sequence caps as Screen 2: 360 turns, 15M total tokens, $2.25, 7,200 s wall, and 600 s per oracle. Cap hits and broken patches are ordinary failures. Keep the one-infrastructure-retry rule (§6).

## 5. Metrics and decision rules

- **Primary:** R_tok = Σ total processed tokens(v3) / Σ total processed tokens(vanilla), cache reads included, over matched sequence × repeat pairs. Sequence-cluster bootstrap with `metrics.paired_summary`, 10,000 resamples, seed 84137, for the 95% Δ% interval. U = 1 + upper endpoint of total-token Δ% / 100. Same method as Screen 2.
- **HUMAN CHOICE — quality tolerance, frozen before mining.** Post hoc model: per-issue pass probabilities pooled from the four Screen-2 outcomes; 200,000 independent Bernoulli simulations under equal arms and under a −0.2 v3 pass-probability loss (clipped at 0). The estimates are fragile: only four issue positions had mixed outcomes, 0/4 and 4/4 were treated as certain, and runs/issues may be correlated. Options below define **regression triggers**; a trigger gives outcome “quality regression.” The loss scenario is about six expected final-pass losses over 36 outcomes at two repeats.

| Option | Rule | Repeats | Modeled false alarm | Modeled detection, −0.2 |
|---|---|---:|---:|---:|
| A, suggested | total v3 final passes < total vanilla − 3 | 2 | 2.47% | 82.68% |
| B | any sequence has >2 fewer v3 final passes | 3 | 3.50% | 78.18% |
| C | one-sided exact paired discordance test, p ≤ 0.05 | 2 | 0.47% | 56.09% |
| C at 3 repeats | same exact test | 3 | 1.30% | 79.24% |

  Option C pairs issue i in r0 with issue i in r0, and likewise r1/r2. Repeat labels are arbitrary; this is a prespecified analysis convention, not randomized matching. The exact p is the upper Binomial(n discordances, 0.5) tail for `vanilla pass / v3 fail` discordances. The human may choose another tolerance, but it needs its own pre-freeze calibration and unambiguous implementation. No quality option demonstrates equal quality; it operationalizes an acceptable regression risk.
- **Outcome classes, first that holds:** (1) not classified: incomplete batch (missing run or awaiting retry), or insufficient data (after symmetric drops, fewer than `max(5, N−1)` of the N frozen sequences with a matched pair); (2) quality regression under the frozen option; (3) confirms a ≥60% saving if U ≤ 0.40 and wall ratio < 1; (4) confirms a ≥30% saving if U ≤ 0.70 and wall ratio < 1; (5) confirms a saving if U < 1 and wall ratio < 1; (6) saving not confirmed. Wall ratio is the ratio of summed runner `wall_seconds` on matched pairs. The quality gate is checked before every saving class. The rates in the table are calibrated for N=6; adding sequences requires pre-freeze recalibration of the chosen rule.
- Secondary only: cost ratio; wall bootstrap interval; provider, tool, agent-session and background-wait seconds; uncached input + output; mean/peak prompt; per-sequence token ratios; per-issue snapshot and final pass counts; P2 decision kinds/checkpoints/archive readbacks and tail-guard fires. None can change the class. Report all runs and exclusions.

## 6. Infrastructure, harness and sleep guard

- One retry at the same order position, `<run>-retry1`, for an infrastructure failure. A double infrastructure failure drops the sequence × repeat pair **for both arms**. The first valid attempt scores. Cap hits, grading assertion failures and broken patches are ordinary failures, never retried for quality. A reference fix failure in the grading environment is investigated as a grader defect before unblinding/scoring; any correction regrades **all** runs of that issue symmetrically and is disclosed.
- **Close these gaps before the freeze:** retain each oracle's stdout/stderr, exit, duration and command under its run directory for snapshot and final grades (the Screen-2 runner deleted these); hash or inventory the logs in the run result. Log each P2 checkpoint's newly committed decision IDs and `Decision.kind` (`earlier-task`, `aged-result`, `written-view`, `old-args`) in ctx telemetry; record archive reads. Test log retention and telemetry with synthetic runs. Freeze the runner and extension only after these checks pass.
- **Restart:** if the chain process dies, allow exactly one re-invocation of the *identical* batch command; the driver skips completed cells and does not overwrite an incomplete run directory. Disclose the interruption, any retry and machine-state break. No ad hoc extra runs.
- **Sleep guard:** before each run and after each run, log wall and monotonic timestamps plus host boot identifier/uptime; if the host slept or restarted between them, stop the chain and classify the affected attempt as infrastructure-interrupted. A restart follows the one-re-invocation rule. The guard, threshold and recovery path are frozen and tested before the screen; no manual judgment about a slow run. **HUMAN CHOICE:** choose the monotonic-vs-wall drift threshold from a dry-run baseline before freezing.

## 7. Procedure

1. Finish pilot and any Stage 2 DEV. Decide §2 repository rule, §4 repeats, §5 quality option and §6 sleep threshold. Implement and test the harness changes. Freeze the exact selection code, no later miner amendments.
2. Mine and seal the new sequences under §2. Validate every bundle and reference in the grading environment. The coordinator receives only allowlisted metadata. Fill §10 with ids/hashes and scan counts, without looking at bundle contents.
3. Freeze protocol, arm, ctx-next modules, price snapshot, runner, metrics, batch driver, analysis script and all sequence bundles into a manifest. Record hashes and the order seed in §11 and the ContextRelay ledger **before unlock**. A smoke run on DEV material checks the frozen harness.
4. Unlock; verify the sealed hashes; run the seeded sequential batch under the frozen caps and restart/sleep rules. Produce the report with no DEV flag. Publish all planned cells, retries, missing data and the binding outcome whatever it is.

## 8. Known limitations

- Six sequences from one developer's repositories remain a screen, not a population estimate. Method A's reverted historical fixes are artificial. Even with unseen commits, reused repositories reduce independence from prior DEV/screen work.
- The quality calibration is post hoc and model-dependent, especially for always-pass/fail issues. A tolerance trades away sensitivity to small real losses. A selected v3 bundle may change behavior, and the screen cannot isolate its components.
- The single model/host, provider variability, machine load and host sleep can affect wall time and behavior. Log minute-by-minute load/swap/free disk. A deterministic start rule and order seed must be added to §11 before freeze; neither makes the host a controlled laboratory.

## 9. Burned material: exclusion register (known before screen 3)

These are **task-source references, not a candidate pool**. Each listed task bundle and all of its exact base/fix commits, reference patch hashes, hidden-test hashes, copied DEV/pilot versions and overlapping fixes are excluded. The short SHA prefixes below are for review; the miner uses the **full values** from `ds/.bench/tasks/{sealed,dev}/**/task.json`, the sequence manifests and prior miner leftovers. For Go and Rust single tasks, the recorded prefix is the source-clone HEAD (`original_sha`/`src_clone_head_sha`), because the task JSON does not name a unique fix commit; their base SHA and patch/test hashes still enter the denylist. Before mining, export and hash the full machine-readable denylist and resolve any absent historical fix id from the task evidence. No candidate proceeds with an unresolved overlap.

| Material already used | Repository | Recorded commit prefixes in issue order |
|---|---|---|
| Screen 1 sealed `seq-headless-01` | headless | 961034f22a8e, 0f9f39594ead, 749ba43a9919 |
| Screen 1 sealed `seq-umwelt-01` | umwelt | 3b50811aefef, ad3c18e49c03, bd0551888a36 |
| Screen 1 DEV `seq-headless-02` | headless | 6f6a34070bf7, 0f5ff920a796, e6ce0c9a2857 |
| Screen 1 DEV `seq-umwelt-02` | umwelt | 9db5104607a8, 93f22746e665, 6bf3330d34d8 |
| Screen 2 `seq2-llm-01` | llm | fc9c66313d3b, bab67026d79a, 81f710abf3f7 |
| Screen 2 `seq2-openra-01` | x_OpenRA | 43561f0c5483, 096ad0c413be, bd53aa734e78 |
| Screen 2 `seq2-pi-01` | ds_pi | 8c727937854b, d7951ec3624f, 58541ee7216b |
| Screen 2 `seq2-pi-02` | ds_pi | fde6d778f80e, ab9e6f89b453, 0fdec07ba397 |
| Screen 2 `seq2-umwelt-01` | umwelt | fb6e4179545b, f221742acd96, 2dfe9dacadfd |
| Screen 2 `seq2-umwelt-02` | umwelt | bbf5fa1f0776, 95b1a7680b89, 6120589a3768 |
| Screen 1 sealed singles `cs-openra-01`; `go-unrealagent-01`; `py-llm-01`; `rs-grok-build-02`; `ts-pi-01` | x/OpenRA; ds/unreal-agent; llm; temp_grok-build; ds_pi | a4317fec575f; b7c9bf1c5c2f*; 3a9915751c8a; a4221165824e*; bfa6862400d0 |
| DEV singles `cs-openra-02`; `go-unrealagent-02`; `py-umwelt-01`; `rs-grok-build-01`; `ts-headless-01` | x/OpenRA; ds/unreal-agent; umwelt; temp_grok-build; headless | 797c71e500d9; b7c9bf1c5c2f*; 54039e9cca74; a4221165824e*; 038cf4be7753 |

`*` marks source-clone HEAD, not an identified fix commit. The five pilot DEV copies of Screen-2 sequences (`seq2-umwelt-01`, `seq2-umwelt-02`, `seq2-llm-01`, `seq2-pi-01`, `seq2-openra-01`) repeat already-listed commits and add no new source commit. Any Stage 2 task added later must be appended to this register **before** selection.

## 10. Sealed sequences (blank until mining; fill before freeze)

Record id, repository, language, issue count, SHA256SUMS hash, scanned/rejected counts and all selection substitutions from the miner's allowlist. The coordinator must not read the sealed material before unlock.

## 11. Freeze record (blank until decisions and mining are complete)

Record human choices, exact treatment env/arm, quality rule and repeat count, sleep threshold, start/load rule, seed, protocol and manifest hashes, frozen file hashes, smoke result, machine state and publication receipts before unlock.
