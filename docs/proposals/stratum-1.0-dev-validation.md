# Stratum 1.0: DEV validation (pilots and release check)

Status: DEV evidence, written 2026-09-24/25.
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

- **seq2-llm-01: the tail guard.**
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
- **The tail guard is off in 1.0.** It stays an opt-in, marked experimental.
- **The pi-01 loss is treated as noise.**

## 2. v3-lite re-pilot (batch `pilot-v3lite`)

<!-- FILL after the batch: arm, runs, table, per-issue grades, rule R1–R3 evaluation, decision. -->

## 3. Requirement hits (batch B2)

<!-- FILL: offline check, B2 runs, rule (a)/(b) evaluation, decision. -->

## 4. Release check of the 1.0 bytes (batch B3)

<!-- FILL: design, table, stop-ship evaluation, lever telemetry, drift check. -->

## 5. What 1.0 ships

<!-- FILL -->

## 6. Disclosures

- **Historical controls.** Sections 1–3 compare against runs made one day earlier: the same model and harness, but a different provider state and machine load. The release check (section 4) adds concurrent vanilla runs for that reason.
- **A combined arm in section 1.** It could not identify a lever by itself. The attribution rests on transcripts and telemetry.
- **Small samples.** Two repeats per sequence cannot detect small quality differences. Issue-level pass rates on these sequences range from 0% to 100%, and several issues are coin flips. The rules therefore target gross harm and mechanisms.
- **seq2-pi-02** was copied to DEV on 2026-09-24 ~23:30, for the release check. It is byte-identical to its sealed original, which is unchanged.
