# Stratum 1.0 and 1.1: DEV validation (pilots and release checks)

Status: DEV evidence, written 2026-09-24/25. Sections 1–7 cover 1.0; section 8 covers 1.1's turn budget.
- **Sequences:** every run here uses DEV copies of the six screen-2 sequences. They were burned when screen 2 finished and are not held-out data.
- **Controls:** unless a section says otherwise, the controls are the historical screen-2 runs of the same sequences: the same model (GLM-5.3-flash, thinking low), OMP 18.2.9, the same caps and machine, one day earlier.
- **Decision rules:** every rule that decided a lever was written down before the results it used (files and hashes below).
- **What this cannot support:** a general claim. The 1.0 README claims stay tied to screens 1 and 2.

Where this came from: after screen 2 ([results](long-session-gate-screen2-results.md), outcome "quality regression"), the human asked to fine-tune what works and to work to a stable 1.0. The sequence was:
1. offline candidates ([Stage 0](v3-stage0-findings.md));
2. one live pilot of the combined candidates;
3. a re-pilot without the lever that failed;
4. a check of a sharper requirements pointer;
5. a release check of the exact 1.0 bytes against concurrent vanilla runs.

## 1. Stage 1 pilot: the combined v3 arm (batch `pilot-v3`)

- **Arm `stratum-v3`:** ctx-next at sha256 `c9ceb30a…` with SLIM, PARALLEL, CARD and TESTHINT, the issue boundary (protect 1), the requirements line in the card, and the hybrid tail guard.
- **Runs:** 5 DEV sequences × 2 repeats, seed 5301, 19:28–22:49 CEST. All 10 runs finished with no infrastructure failure.
- **Deviation, disclosed when the pilot was planned:** one combined arm rather than one lever at a time. That was to fit one evening.
- **Stop rule:** if v3 passes fewer final issues than stratum-v2 on any sequence, attribute the loss from telemetry and transcripts, then isolate levers.

| sequence | arm | runs | final passes | tokens | cost $ | uncached in+out | turns | wall s |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| seq2-umwelt-01 | vanilla | 2 | 4 | 8,965,097 | 0.317 | 240,937 | 171 | 2,390 |
| seq2-umwelt-01 | stratum-v2 | 2 | 3 | 4,224,462 | 0.180 | 327,694 | 128 | 1,360 |
| seq2-umwelt-01 | stratum-v3 | 2 | 4 | 4,305,356 | 0.179 | 294,540 | 121 | 1,338 |
| seq2-umwelt-02 | vanilla | 2 | 6 | 2,620,829 | 0.097 | 102,877 | 83 | 971 |
| seq2-umwelt-02 | stratum-v2 | 2 | 6 | 2,099,072 | 0.083 | 134,208 | 74 | 780 |
| seq2-umwelt-02 | stratum-v3 | 2 | 6 | 1,711,647 | 0.066 | 82,975 | 65 | 808 |
| seq2-llm-01 | vanilla | 2 | 3 | 22,272,268 | 0.750 | 363,276 | 267 | 4,696 |
| seq2-llm-01 | stratum-v2 | 2 | 4 | 13,576,113 | 0.512 | 552,881 | 278 | 4,465 |
| seq2-llm-01 | stratum-v3 | 2 | 2 | 24,201,852 | 0.873 | 780,092 | 397 | 6,223 |
| seq2-pi-01 | vanilla | 2 | 3 | 15,445,590 | 0.533 | 303,126 | 276 | 3,259 |
| seq2-pi-01 | stratum-v2 | 2 | 3 | 12,662,258 | 0.479 | 516,146 | 310 | 3,849 |
| seq2-pi-01 | stratum-v3 | 2 | 2 | 8,153,451 | 0.313 | 368,939 | 259 | 2,419 |
| seq2-openra-01 | vanilla | 2 | 5 | 2,632,301 | 0.098 | 100,973 | 113 | 1,336 |
| seq2-openra-01 | stratum-v2 | 2 | 6 | 2,161,807 | 0.091 | 157,967 | 104 | 1,629 |
| seq2-openra-01 | stratum-v3 | 2 | 6 | 2,016,939 | 0.080 | 108,011 | 96 | 1,212 |

Over the 10 matched repeats, as ratios of sums:

| stratum-v3 against | tokens | cost | uncached in+out | turns | wall |
|---|---:|---:|---:|---:|---:|
| vanilla | 0.778 | 0.842 | 1.471 | 1.031 | 0.948 |
| stratum-v2 | 1.163 | 1.122 | 0.968 | 1.049 | 0.993 |

Per-issue final grades (P = pass). The two repeats of each sequence are separated by a space:

| sequence | vanilla | stratum-v2 | stratum-v3 |
|---|---|---|---|
| seq2-umwelt-01 | PPF PPF | PFF PPF | PPF PFP |
| seq2-umwelt-02 | PPP PPP | PPP PPP | PPP PPP |
| seq2-llm-01 | FPP FFP | FPP FPP | FFF FPP |
| seq2-pi-01 | PPF FPF | PPF FPF | FPF FPF |
| seq2-openra-01 | PPP PPF | PPP PPP | PPP PPP |

**The stop rule fired on seq2-llm-01 (2 against 4) and seq2-pi-01 (2 against 3).** Attribution:

- **seq2-llm-01: the tail guard (attribution later weakened, see section 5).**
  - **r0.** The guard fired at issue-1 turn 74. Issue 1 then ran to 224 turns and hit the sequence token cap, which ended the run. Issues 2 and 3 got 12 and 0 turns, and all three failed. stratum-v2 took 92 and 102 turns on the same issue before moving on.
  - **r1.** Issue 1 ran 129 turns, and issues 2 and 3 passed.
  - None of the four guard fires in the pilot was followed by a solve.
  - Issue 1 of llm-01 has never been solved, in any arm.
- **seq2-pi-01: not attributable to a lever.** The lost issue is issue 1 (FF, against stratum-v2's PF).
  - It failed at its own snapshot, before any guard fire. The guard fired on issue 3.
  - Earlier-task eviction cannot act on the first issue, and the requirements line does not fire on ds_pi.
  - Across the four earlier runs of both arms, issue 1 passed 2 times. Two failures in a row are consistent with chance.
- **The requirements line and seq2-umwelt-01 issue 2.** This issue passes exactly in the runs that read `docs/tickets/V2-048.md`, the ticket that specifies it. That holds in 6 of 6 runs: 4 read the ticket and passed, 2 did not and failed.
  - v3 r0 read it and passed.
  - v3 r1 had the requirements line in its card. Its first search was nevertheless limited to `src/`, it never read the ticket, and it failed.
  - v3 r1 is also the only run so far to solve issue 3.
- **Issue-boundary telemetry.** Decision kinds are reconstructed by replay. Only one run (pi-01 r0) committed "earlier-task" stubs (8). In every other run, the regular aging rules had already covered the earlier tasks.
- **Archive read-backs.** One run (umwelt-01 r1) read an archived copy back twice.

**Decisions.** Both were taken before the re-pilot and are recorded in `ds/.bench/analysis/v3lite-decision-rule.md` (sha256 `8ed91c8b…`):
- **The tail guard is off in 1.0.** It stays an opt-in, marked experimental. Section 5 later found the same cap starvation without the guard, so the decision now rests on the guard's lack of benefit, not on causation.
- **The pi-01 loss is treated as noise.**

## 2. v3-lite re-pilot (batch `pilot-v3lite`)

- **Arm `stratum-v3lite`:** the pilot-v3 arm without the tail guard, on the same ctx-next bytes (`c9ceb30a…`). That leaves the issue boundary (protect 1) and the requirements line in the card.
- **Runs:** seq2-llm-01, seq2-pi-01 and seq2-umwelt-01 × 2 repeats, seed 5302, 22:50–01:18 CEST. All 6 runs finished, with no infrastructure failure.
- **The human approved the re-pilot** at ~22:45. Its rule (R1–R3) was written and hashed at ~23:05, before any v3-lite grade existed (`ds/.bench/analysis/v3lite-decision-rule.md`, sha256 `8ed91c8b…`).

| sequence | arm | runs | final passes | tokens | cost $ | uncached in+out | turns | wall s |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| seq2-llm-01 | vanilla | 2 | 3 | 22,272,268 | 0.750 | 363,276 | 267 | 4,696 |
| seq2-llm-01 | stratum-v2 | 2 | 4 | 13,576,113 | 0.512 | 552,881 | 278 | 4,465 |
| seq2-llm-01 | stratum-v3lite | 2 | 4 | 15,808,226 | 0.582 | 588,194 | 297 | 3,581 |
| seq2-pi-01 | vanilla | 2 | 3 | 15,445,590 | 0.533 | 303,126 | 276 | 3,259 |
| seq2-pi-01 | stratum-v2 | 2 | 3 | 12,662,258 | 0.479 | 516,146 | 310 | 3,849 |
| seq2-pi-01 | stratum-v3lite | 2 | 3 | 17,733,168 | 0.653 | 625,840 | 407 | 3,922 |
| seq2-umwelt-01 | vanilla | 2 | 4 | 8,965,097 | 0.317 | 240,937 | 171 | 2,390 |
| seq2-umwelt-01 | stratum-v2 | 2 | 3 | 4,224,462 | 0.180 | 327,694 | 128 | 1,360 |
| seq2-umwelt-01 | stratum-v3lite | 2 | 3 | 6,074,627 | 0.238 | 331,715 | 165 | 1,330 |

Over the 6 matched repeats, as ratios of sums:

| stratum-v3lite against | tokens | cost | uncached in+out | turns | wall |
|---|---:|---:|---:|---:|---:|
| vanilla | 0.849 | 0.921 | 1.704 | 1.217 | 0.854 |
| stratum-v2 | 1.300 | 1.257 | 1.107 | 1.214 | 0.913 |

Per-issue final grades, with turns per issue:

| run | grades | turns (issues 1–3) |
|---|---|---|
| llm-01 r0 | FPP | 89, 28, 15 |
| llm-01 r1 | FPP | 120, 33, 12 |
| pi-01 r0 | PPF | 40, 24, 161 |
| pi-01 r1 | FPF | 27, 13, 142 |
| umwelt-01 r0 | PPF | 13, 36, 48 |
| umwelt-01 r1 | PFF | 15, 29, 24 |

**The rule.**
- **R1: gross harm.** Pooled final passes were 10 of 18. The threshold was ≤ 7, so it did not fire. stratum-v2 and vanilla also passed 10.
- **R2: attribution.** Four issues nearly always passed before: llm-01 issues 2 and 3, pi-01 issue 2 and umwelt-01 issue 1. All four passed in both runs, so no attribution check was needed.
- **R3: loops.** No run hit a cap.
- **Decision:** under the rule, the issue boundary and the requirements line stay.
- **Later deviation:** the code review (section 3) then turned the issue boundary off by default for a reason this pilot cannot address (M2: in interactive use a follow-up looks like a new task). That deviation is disclosed.

**What the re-pilot shows.**
- **Without the tail guard, llm-01 returned to stratum-v2's result** (FPP in both runs), with 89 and 120 turns on issue 1. stratum-v2 took 92 and 102; with the guard, 224 and 129. This was consistent with the guard causing the section-1 loss. Section 5 later found the same starvation without the guard, so the attribution is uncertain.
- **The requirements line in the card did not change whether the agent reached the specification.** Across all 8 umwelt-01 runs, issue 2 passed exactly in the runs whose tool results showed V2-048's specification while they worked on it. That is either the ticket `docs/tickets/V2-048.md` or its machine-readable contract `.dogfood/tickets/V2-048.contract.yaml`.
  - 5 of 5 such runs passed; 0 of the 3 others did.
  - v3-lite r0 reached only the contract, through a repository-wide grep, and opened neither file. The other four passing runs opened the ticket by name.
  - With the requirements line, 2 runs out of 4 reached the specification (v3 r0, v3-lite r0). Without it, 3 out of 4 did (vanilla r0 and r1, stratum-v2 r1).
  - That is the motivation for requirement hits, which name the document itself (section 4).
- **Tokens: higher than stratum-v2 on these three sequences, but not attributable to the levers.** On llm-01 and pi-01 the v3-lite arm differs from stratum-v2 only marginally:
  - the requirements line does not fire there;
  - the boundary committed "earlier-task" stubs in only 1 run of the 4 on those sequences (pi-01 r1: 3 stubs; the other was umwelt-01 r0: 1 stub).

  The difference therefore mostly shows run-to-run variance on never-solved tails.
  - **Spread within stratum arms:** per-run tokens on pi-01 were 5.3M and 7.4M (stratum-v2), 3.6M and 4.5M (v3) and 6.8M and 11.0M (v3-lite).
  - **Where the extra went:** the longest v3-lite tails were pi-01 issue 3 (161 and 142 turns, against stratum-v2's 129 and 91), which has never been solved by any arm.
  - The token claims of 1.0 do not rest on these pilots.

## 3. Code review of the release candidate

`extension/` was reviewed three times before its bytes were pinned for the live checks:
1. Codex C20: read-only review.
2. An independent adversarial Claude review. It drove both `extension/` and `integrations/ctx-next/` through a simulated OMP session, used OMP's real extension loader, and ran targeted reproductions.
3. Codex C21: read-only re-review of the fixes.

| Finding | Severity | Resolution |
|---|---|---|
| Duplicate anchors could restore stripped reasoning in an unchanged history (C20) | major in effect | The stored cutoff is kept while its position still holds the anchored message |
| Fractional counts in `STRATUM_CTX_CONFIG` made the context handler throw (C20) | minor | Counts must be whole numbers; `protectRecentAssistant` ≥ 1 |
| Switching sessions A → B → A dropped A's in-memory state (C20) | minor | Runtimes are kept per session id (bounded) |
| M1: a rewind or `/tree` jump in the same session caused a cache break on every later call (up to 9) | major | The cutoff is re-based once and persisted. The harness rewind scenario now has one break at the rewind instead of 7 creeping ones |
| M2: the issue boundary treated steering and agent-sent messages as new tasks | major | Those messages are ignored. The boundary is **off by default**, because a follow-up on the same task is indistinguishable from a new task |
| M3: slimming removed documentation of capabilities that exist in a general OMP setup | major | Schemes whose tools are present are kept. Slimming is **off by default** (it was on in both screens, with a restricted tool set) |
| M4: synchronous ripgrep (test hints, requirement hits) froze the whole host on huge trees (22.6 s for a 10-file edit on 93k files) | major | Async ripgrep with a deadline, an output cap and `--no-config`. Test hints share a 2.5 s budget per edit. On 186 files from 7 benchmark repositories the hints are identical to the synchronous ones |
| M5: levers on by default without confirmatory evidence | major (process) | The issue boundary and slimming are now off. Requirement hits stay subject to the rule in section 4. The README labels the DEV-only status |
| m1: `/fork` discarded the state and forced a full cache rebuild | minor | A fork continues from its parent's decisions. In the harness fork scenarios, 1.0 now has the same cache breaks as ctx-next |
| m2: the card could be lost (re-emitted event) or duplicated (resume) | minor | The card goes in until the model context shows it; a resumed history is checked first |
| m3: the user's ripgrep config changed results | minor | `--no-config` |
| m4: `spec/` (RSpec) or `issues/` code directories were taken as requirements | minor | A majority of the files must be written documents |
| m5: `UTF-8`, `SHA-256`, `ISO-8601`, `CVE-…` and `GPT-4` were read as ticket ids | minor | Stop-list |
| m6: a path with a newline was split into a wrong name | minor | Hinted documents must exist |
| m7: `/move` leaves stale archive paths (pre-existing) | minor | Not fixed; documented as a limitation |
| m8: a relative archive dir resolved against the process cwd | minor | Resolved against the session cwd |
| m9: inherited object keys counted as known config keys | minor | Own-property check |
| m10: unbounded output from requirement-hit searches | minor | `--max-count` per document |
| C21: on Claude-family models the card was re-injected at every prompt | minor | Card detection runs before the append-only guard |

**Equivalence.** With the pilot's settings (`STRATUM_CTX_SLIM=1 PARALLEL=1 CARD=1 TESTHINT=1 SPECHITS=0`, boundary on with protect 1), the reviewer's harness session was compared with ctx-next. It has 3 tasks, 96 tool turns, thinking, bulky reads, greps, test logs and edits. All 294 recorded outputs are byte-identical, with the same 9 cache breaks at the same positions.

**Side effect.** The reviewer's live-loader test overwrote OMP's terminal breadcrumb in `~/.omp/agent/terminal-sessions/` and added two session-registry entries. It is reported to the human; nothing under `~/.omp` was deleted.

**Pinned release candidate.** Commit `e070c4d` (the worktree `ds/stratum-rc`); `extension/index.ts` sha256 `fc2c7de5…`. Arm `stratum-1_0`: the runner refuses a `.` in run ids, so the variant is not `stratum-1.0`. There is no `ctx_env`: the checks run the defaults exactly as a user gets them.

**Live smoke** (`smoke-1_0-go-unrealagent-02`, DEV). PASS: 302,650 tokens, 124 s, 17 calls, one async test hint (78 ms), no extension error. The screen-3 harness retained the oracle output with its inventory. This was its first live use. The smoke ran at 23:53 CEST, concurrently with re-pilot run 2 (pi-01 r0), which is disclosed; it affects that run's wall time at most.

## 4. Requirement hits (batch B2)

**The lever.** For each task, requirement hits look up the task's compound identifiers and ticket-style ids in the requirement directories the repo card found. They add one hidden line naming at most three documents ([`spec-hits.ts`](../../extension/spec-hits.ts)).

**Offline check** on the prepared checkouts, before any live run:

| issue | hint |
|---|---|
| seq2-umwelt-01 issue 1 | none (no compound identifier shared with two docs) |
| seq2-umwelt-01 issue 2 | V2-048 and V2-039 (V2-048 shows `PRODUCTION_EVIDENCE_MISSING`, the new code the task asks for) |
| seq2-umwelt-01 issue 3 | V2-045, named in the task |
| seq2-umwelt-02 issue 1 | none |
| seq2-umwelt-02 issue 2 | V2-007 and V2-010 |
| seq2-umwelt-02 issue 3 | an ADR on T36 sittings |
| llm, ds_pi, OpenRA, unreal-agent | nothing (no requirement directories) |

**Runs.**
- **Setup:** batch `release-b2`, the pinned release candidate (`stratum-1_0`, defaults, section 3), seq2-umwelt-01 × 2 repeats, seed 5303, 01:18–01:41 CEST.
- **Completion:** both runs finished, with no infrastructure failure.
- **Rule:** fixed before the runs (`ds/.bench/analysis/release-1.0-check.md`). Its mechanical part was applied automatically by `release_b3_gate.sh`; the result is in `analysis/release-b2-gate.json`.

| run | grades | turns (issues 1–3) | tokens | hinted documents opened |
|---|---|---|---:|---|
| r0 | PPF | 8, 22, 24 | 1,868,289 | issue 2: V2-039, V2-048; issue 3: V2-045 |
| r1 | PPF | 13, 21, 24 | 2,032,252 | issue 2: V2-039, V2-048; issue 3: V2-045 |

- **(a) Harm:** issue 1 passed in both runs. No extension error was logged.
- **(b) Mechanism:** in both runs, the agent opened every hinted document while working on the issue it was hinted for.
- **Decision: requirement hits stay on by default.**

**All seq2-umwelt-01 runs so far.** The sequence is descriptive and small; one sequence, two repeats per arm.

| arm | issue 2 passed | reached the V2-048 specification in issue 2 | tokens (2 runs) | turns (2 runs) |
|---|---:|---:|---:|---:|
| vanilla (screen 2) | 2/2 | 2/2 | 8,965,097 | 171 |
| stratum-v2 (screen 2) | 1/2 | 1/2 | 4,224,462 | 128 |
| stratum-v3 (pilot) | 1/2 | 1/2 | 4,305,356 | 121 |
| stratum-v3lite (re-pilot) | 1/2 | 1/2 | 6,074,627 | 165 |
| 1.0 RC (B2) | **2/2** | **2/2** (opened by name, after the hint) | **3,900,541** | **112** |

With the pointer, the agent reached the specification in both runs. Without the pointer, the stratum arms reached it in 3 of 6 runs, and issue 2 passed exactly when they did. Issue 3 still failed in both runs, even though the agent opened its ticket (V2-045). It has been solved once in 10 runs across all arms. **Limits:** one motivating issue in one repository, two runs, historical controls. This is consistent with the mechanism, not proof of an effect.

## 5. Release check of the 1.0 bytes (batch B3)

**Design.**
- **Runs:** the pinned release candidate (`stratum-1_0`, defaults, no `ctx_env`) against vanilla OMP 18.2.9, run concurrently in a seeded order (seed 5304). 6 DEV sequences × 1 repeat = 12 runs, 01:41–05:41 CEST.
- **Completion:** all 12 finished, with no infrastructure failure, retry or dropped cell. It was the first batch on the screen-3 harness; oracle logs were retained.
- **Rules:** fixed before any 1.0 run (`ds/.bench/analysis/release-1.0-check.md`).

| sequence | 1.0 grades | vanilla grades | 1.0 tokens | vanilla tokens | ratio | 1.0 turns | vanilla turns |
|---|---|---|---:|---:|---:|---:|---:|
| seq2-llm-01 | FFF | FPP | 15,034,301 | 7,416,160 | 2.03 | 250 | 103 |
| seq2-openra-01 | PPP | PPP | 3,371,233 | 2,355,787 | 1.43 | 114 | 74 |
| seq2-pi-01 | FPF | FPF | 2,923,639 | 12,704,066 | 0.23 | 101 | 197 |
| seq2-pi-02 | PPP | PPP | 2,639,188 | 3,389,067 | 0.78 | 91 | 66 |
| seq2-umwelt-01 | PPF | PPP | 3,255,455 | 4,471,196 | 0.73 | 79 | 81 |
| seq2-umwelt-02 | PPP | PPP | 939,253 | 1,031,514 | 0.91 | 36 | 36 |

**Stop-ship rules.**

| rule | observed | verdict |
|---|---|---|
| Quality: 1.0 final passes ≤ vanilla's − 4 | 12 against 15, a difference of **−3** | not triggered |
| Quality: at ≤ −2, a transcript check of each lost issue | 3 lost issues checked (below) | none traced to a 1.0 lever |
| Stability: an extension `error` record in any 1.0 run | none | pass |
| Levers visible where they apply | a `start` record with the 1.0 defaults and no warnings, the card, test hints and checkpoints in all six runs, P3 projections in two, requirement hits in both umwelt runs | pass |

**Outcome under the rules: release.** The −3 is not reassuring. Under the equal-quality model used to set the rule, a difference of −3 or worse has a probability of 2.7% (plug-in) to 9.8% (smoothed). The rule fixed before the runs treats it as tolerable, provided no loss traces to a lever. The transcript checks found none:

- **seq2-llm-01 issues 2 and 3 (one run).** The run spent all 250 turns on issue 1, which no arm has ever solved, and hit the sequence token cap of 15M before issues 2 and 3 started.
  - **What the agent did:** it tried to enforce a memory quota natively. It wrote, compiled and injected C interposition libraries (`DYLD_INSERT_LIBRARIES`): 118 such commands and 39 `sleep` calls. It ran no tests at all, and its 19 edits all came in the last quarter of the run.
  - **Other runs:** every llm-01 run in every arm touches this approach (1–16 native commands; vanilla 3–5). This run went much further.
  - **Evictions:** of 33 repeated calls, 5 followed an eviction of their earlier result. All 5 were re-reads of source files or a glob; none was a repeated experiment.
  - **Levers:** requirement hits, the boundary, slimming and the tail guard were all inactive on this repository.
  - **Verdict:** no link to a 1.0 lever found. The run's own choices on a never-solved issue used up the token budget.
- **seq2-umwelt-01 issue 3.** The final patch failed one of four oracle tests (`test_ood_suite_fixture_is_frozen_with_constructed_provenance`; retained oracle log). Vanilla passed all four, its first solve of this issue; it has now been solved in 2 of 12 umwelt-01 runs across all arms.
  - The requirement hint named V2-045, the ticket the task itself names, and the agent read it.
  - The only eviction during issue 3 was an early locator `grep`.
  - **Verdict:** no link to a 1.0 lever found. The final patch missed one fixture-provenance test on a hard issue.

**Tokens, cost and time (descriptive; the rules did not use them).**
- **Over the 6 pairs:** tokens 0.898, cost 1.003, uncached input + output 1.945, turns 1.205 and wall time 1.367.
- **This check did not reproduce the screen-2 saving** (0.689, 12 pairs). One capped run decides the sum. Per-sequence ratios range from 0.23 to 2.03.
- **A post hoc sensitivity** without seq2-llm-01 gives 0.548. It is shown only to size that run's effect; it is not a result.
- **Drift check:** the concurrent vanilla runs used 1.13× the tokens of the historical screen-2 vanilla mean per repeat, within the run-to-run spread. The vanilla grades (15/18) were above their historical mean (13.5/18 per repeat). The largest single difference is umwelt-01 issue 3.

**A correction to section 1.** A second llm-01 run hit the token cap in the same way, and it had no tail guard. So the guard is not established as the cause of the pilot-v3 starvation. Across the llm-01 runs:
- stratum-family arms hit the cap in 2 of 7 runs (stratum-v2 ×2, v3 ×2, v3-lite ×2, 1.0 RC ×1): v3 r0 with the guard, and the 1.0 RC without it;
- vanilla hit it in 0 of 3, though one vanilla run used 14.5M tokens and lost issue 2.

The guard stays off because it showed no benefit (none of its 4 fires was followed by a solve), not because it was shown to cause the starvation. Long explorations of the never-solved issues remain the largest open problem. They decide the token sums in both screens and in this check.

## 6. What 1.0 ships

| Lever | 1.0 default | Basis |
|---|---|---|
| P1 reasoning control, P2 checkpoint eviction, P3 output projection | on (screened settings) | Screens 1 and 2 (bundle) |
| Batching nudge, repo card, test hints | on | Screens 1 and 2 (bundle); DEV3 ablation for card and hints |
| Requirement directories in the repo card | on | Motivated by the lost screen-2 issue. It fires only where the directories exist. Sections 1–2: no harm, but no effect on reaching the specification by itself |
| Requirement hits | on | Section 4 (B2): the rule passed; the hinted tickets were opened in both runs |
| Prefix slimming | **off** (was on in both screens) | Section 3, M3: it can hide capabilities of a general OMP setup |
| Issue boundary | **off** (opt-in) | Section 3, M2: it cannot tell a follow-up from a new task. Its mechanical gain in replay was small (+1.6 pp) |
| Tail guard | **off** (experimental) | Sections 1 and 5: no benefit (none of 4 fires was followed by a solve). A run with the guard hit the token cap, and so did a later run without it, so causation is uncertain |
| Lexical briefing | off (experimental) | Screen-1 protocol §6: poor localisation |

The release candidate's bytes are the release's bytes: `extension/` at `e070c4d` = tag `v1.0.0`; later commits change only documentation.

Section 5's rules allow the release. The tag `v1.0.0` marks it.

## 7. Disclosures

- **Historical controls.** Sections 1, 2 and 4 compare against runs made one day earlier: the same model and harness, but a different provider state and machine load. The release check (section 5) adds concurrent vanilla runs for that reason.
- **A combined arm in section 1.** It could not identify a lever by itself. The attribution rests on transcripts and telemetry.
- **Small samples.** Two repeats per sequence cannot detect small quality differences. Issue-level pass rates on these sequences range from 0% to 100%, and several issues are coin flips. The rules therefore target gross harm and mechanisms.
- **seq2-pi-02** was copied to DEV on 2026-09-24 ~23:30, for the release check. It is byte-identical to its sealed original, which is unchanged.
- **Defaults changed after the rules were written.** The rules in `release-1.0-check.md` assumed the issue boundary and slimming would be on. Both were turned off after the code review (M2, M3), for safety, not because of any result. The release check therefore tests the defaults a user actually gets.

## 8. Stratum 1.1: the turn budget (batch B4)

**The lever** ([`extension/budget.ts`](../../extension/budget.ts), described in the [technical overview](../../TECHNICAL_OVERVIEW.md#turn-budget-budgetts-new-in-11-opt-in)):
- **Counting:** the budget counts model turns per user task on OMP's `turn_start` event.
- **Note:** ten turns before the limit, a one-time note asks the agent to wrap up.
- **Block:** at the limit, every tool call is blocked, and the reason reaches the model as the tool's error.
- **Abort:** after 3 turns that still call tools, the run is aborted.

**Offline basis** (127 recorded runs with per-turn usage, 254 issues, 288,281,785 tokens; recomputed from the run files for this section):
- 191 issues were solved: median 18 turns, 95th percentile 39, maximum 84. 190 of them took at most 50 turns. The one above 50 was openra-01 issue 3, solved at turn 84 in the 1.0 release check; the six other runs that solved it took 14–18 turns.
- 26 issues ran past 60 turns, and 1 was solved. Together they used 48.3% of all tokens (139,195,905); their turns after turn 60 alone used 25.9% (74,764,787).
- The turns after turn 80 used 17.7% of all tokens (50,953,570). That is an accounting of the tail, not a measured saving. A real stop changes what happens next, so the live saving and any lost solves are unknown.

**Live smoke** (before B4): two OMP 18.2.9 sessions with a limit of 20. In one, the agent was blocked at turn 20 and reported at turn 21; in the other, it wrapped up after the note, at turn 12.

**Design.**
- **Runs:** the release candidate `ds/stratum-rc` at `2023606`, whose defaults then had the budget on at 80. Arm `stratum-1_1`, empty `ctx_env`, manifest `release-b4.json` (46 hashed files, including `budget.ts`).
  - 6 DEV sequences × 2 repeats = 12 runs, seed 5306, strictly sequential, 11:28–14:48 CEST.
  - Same caps and harness as B3. All 12 runs finished, with no infrastructure failure or retry.
- **Controls:** historical only; concurrent vanilla runs were dropped to save time. The controls are every earlier scored run of the same sequences: vanilla (screen 2 and B3), stratum-v2 (screen 2) and 1.0 (B2 and B3).
- **Rules:** written before the batch in `ds/.bench/analysis/release-1.1-check.md` (sha256 `ff1483d3…`, modified 11:27:25; the batch started at 11:28:00).
  - The file itself says "~11:45"; that is a slip, recorded in the ledger at 11:28.
  - The report script that applies the rules, `evals/gate_v1/budget_report.py`, was committed at 11:29:46 (`082a14d`). That was after the batch started, and about 20 minutes before its first issue ended.

**Runs.**

| run | grades | turns per issue | tokens | budget events |
|---|---|---|---:|---|
| llm-01 r0 | FPP | 83, 22, 11 | 5,163,546 | issue 1: note at 70, block at 80 |
| llm-01 r1 | FPP | 84, 29, 12 | 5,575,240 | issue 1: note at 70, block at 80 |
| openra-01 r0 | PPP | 21, 8, 9 | 989,003 | none |
| openra-01 r1 | PPP | 15, 8, 28 | 1,167,349 | none |
| pi-01 r0 | FPF | 19, 16, 72 | 3,620,551 | issue 3: note at 70 |
| pi-01 r1 | FPF | 26, 14, 59 | 3,014,582 | none |
| pi-02 r0 | FPP | 33, 20, 14 | 1,578,176 | none |
| pi-02 r1 | PPP | 48, 11, 20 | 2,295,476 | none |
| umwelt-01 r0 | PPF | 14, 47, 14 | 2,610,967 | none |
| umwelt-01 r1 | PFF | 14, 25, 42 | 2,950,763 | none |
| umwelt-02 r0 | PPP | 19, 10, 13 | 1,289,620 | none |
| umwelt-02 r1 | PPP | 12, 10, 18 | 1,248,665 | none |

**Rules and outcome.**

| rule | observed | verdict |
|---|---|---|
| R1: pooled final passes ≤ 24 of 36 keeps the budget opt-in | 26 of 36 | not triggered |
| R2: each failed issue with a prior pass rate ≥ 0.75 gets a transcript check; if the budget ended it while the fix was converging, the limit goes to 120 or the budget stays opt-in | 2 such issues; neither had a budget event (below) | not triggered |
| R3: in ≥ 90% of blocked tasks, the agent ends within 3 turns of the block, without the abort | 2 blocked tasks: one ended at turn 83, the other at turn 84; no abort. Compliance 1 of 2 | **triggered** |

**Outcome under the rules: the budget ships opt-in** (`STRATUM_CTX_BUDGET=on`), as the rules require when any of R1–R3 triggers.

**R2 transcript checks.**
- **pi-02 r0, issue 1** (prior 6 of 6).
  - The agent finished on its own at turn 33 with a report, and no budget event happened in the issue.
  - All 3 oracle tests failed with "expected undefined to be true". The agent had added `handleMouse` overrides that return `{ handled: true }`, but the hidden tests' calls returned `undefined`.
  - Not the budget.
- **umwelt-01 r1, issue 2** (prior 9 of 12).
  - The agent finished on its own at turn 25, reporting that all 17 tests of the visible test file passed. No budget event happened in the issue.
  - The hidden oracle failed 1 of its 17 tests (`test_production_append_requires_admitted_evidence_and_refuses_synthetic`).
  - Not the budget.

**R3: what happened after each block.** Both blocked tasks were llm-01 issue 1, which no run of any arm has ever solved.
- **r0:**
  - Blocked at turn 80, on a `grep` the agent sent while a full test run was in the background.
  - At turn 81 the agent replied with its report and no tool call.
  - The background job then finished, and OMP resumed the agent with the job's output. At turn 82 the agent tried to rerun the suite, which was blocked; at turn 83 it reported again.
  - The issue ended at turn 83, within the rule.
- **r1:**
  - Blocked at turn 80, with a report at turn 81.
  - Two background jobs finished later, and each resumed the agent. After the first, one tool call was blocked at turn 82 and the agent reported at turn 83. After the second, it reported at turn 84 without calling a tool.
  - The issue ended at turn 84, 4 turns after the block, where the rule allowed 3.
- **The alternative reading.** Under a different reading of "ends", the agent's first reply after the block, both tasks comply. The report script, committed before any result, reads the rule as the issue's last turn ≤ limit + 3. That reading decides, so R3 triggers.
- **A product finding.** The budget does not stop OMP background jobs from resuming an agent after its report. Each resumption adds at least one turn, and sometimes a blocked tool call. This is the first thing to fix before the budget can be on by default.
- **The note.** In both llm-01 runs, the agent kept working after the note at turn 70, running tests and editing, until the block at turn 80. In pi-01 r0, the note arrived while the agent was already finishing: its test suite was green, and it was checking for a changelog. It ended at turn 72, and the hidden oracle failed that issue.

**Tokens, cost and passes (R4, descriptive; per round = the sum over the six sequences of the per-run means).**

| sequence | 1.1 passes / tokens per run | vanilla | stratum-v2 | 1.0 |
|---|---|---|---|---|
| seq2-llm-01 | 2.0 / 5,369,393 | 1.7 / 9,896,143 (n=3) | 2.0 / 6,788,056 (n=2) | 0.0 / 15,034,301 (n=1) |
| seq2-openra-01 | 3.0 / 1,078,176 | 2.7 / 1,662,696 (n=3) | 3.0 / 1,080,904 (n=2) | 3.0 / 3,371,233 (n=1) |
| seq2-pi-01 | 1.0 / 3,317,566 | 1.3 / 9,383,219 (n=3) | 1.5 / 6,331,129 (n=2) | 1.0 / 2,923,639 (n=1) |
| seq2-pi-02 | 2.5 / 1,936,826 | 3.0 / 2,298,848 (n=3) | 3.0 / 1,748,801 (n=2) | 3.0 / 2,639,188 (n=1) |
| seq2-umwelt-01 | 1.5 / 2,780,865 | 2.3 / 4,478,764 (n=3) | 1.5 / 2,112,231 (n=2) | 2.0 / 2,385,332 (n=3) |
| seq2-umwelt-02 | 3.0 / 1,269,142 | 3.0 / 1,217,448 (n=3) | 3.0 / 1,049,536 (n=2) | 3.0 / 939,253 (n=1) |
| **per round** | **13.0 / 15,751,969 ($0.614)** | 14.0 / 28,937,117 ($0.998) | 14.0 / 19,110,657 ($0.737) | 12.0 / 27,292,946 ($1.043) |

- **Ratios:** 1.1 against vanilla, 0.544× the tokens and 0.616× the cost; against stratum-v2, 0.824× and 0.833×; against 1.0, 0.577× and 0.589×.
- **Attribution.** The budget acted in 3 of the 12 runs.
  - **Against vanilla,** the two largest per-run differences are pi-01 (6.1M) and llm-01 (4.5M). The budget blocked both llm-01 runs. In pi-01 it sent only one note, to an agent that was already finishing, and 1.0's one earlier pi-01 run was about as small as 1.1's. So pi-01's difference cannot be attributed to the budget.
  - **Against 1.0,** the largest difference is llm-01 (9.7M). There, 1.0's one earlier run hit the 15M cap on issue 1, while both 1.1 runs stopped at turn 83–84 and passed issues 2 and 3.
  - With earlier runs as controls, the budget's own share of the difference can't be separated from the other levers and from run-to-run variation.
- **Quality:** 13.0 against 14.0 issues per round for vanilla, and 12.0 for 1.0. The two reliably solved issues that were lost are checked above; neither involved the budget.

**What 1.1.0 ships.** The release candidate with the budget's default turned off.
- **Changes to `extension/` since `2023606`:**
  - in `budget.ts`, an unset or invalid `STRATUM_CTX_BUDGET` now means off, where it meant 80 before;
  - comments;
  - the warning text in `config.ts`;
  - the tests.
- **With `STRATUM_CTX_BUDGET=on`,** the release behaves as the release candidate did in B4.
- **With the default settings,** it registers exactly the handlers 1.0 registers, and so behaves as 1.0. The telemetry `start` record gains a `budget` field.

**Disclosures.**
- **Historical controls.** The controls are earlier runs: screen 2 on 2026-09-24, and B2 and B3 in the night before B4. They used the same model, harness and machine, but a different provider state and machine load. During B4, the 5-minute load average had a median of 17 and a maximum of 57 on 12 CPUs, from the batch's own test runs and the user's other sessions. The coordinator's own work during B4 was documentation, test suites of under a minute, and read-only Codex reviews.
- **Thresholds fitted on the same runs.** The budget's thresholds come from the same 127 runs as the offline basis. B4 ran on burned sequences. Only the held-out screen 3 can test the budget ([protocol](long-session-gate-screen3-protocol.md)). Screen 3 later confirmed a saving for 1.1 with the budget on, but the budget itself sent only 2 wrap-up notes and never blocked ([results](long-session-gate-screen3-results.md)).
- **Two wording corrections to the frozen rules file:**
  - it says the issues past 60 turns "used 26% of all tokens": their turns after turn 60 did, and the whole issues used 48%;
  - it says the other runs solved openra-01 issue 3 in "14–19 turns": the six runs that solved it took 14–18 turns, and the 19-turn run failed it.

  The release candidate's code comment had the first imprecision too, and the release corrects it.
