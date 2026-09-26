# Changelog

All notable changes to Stratum. The product is the OMP context extension in [`extension/`](extension/). The Python package in [`stratum/`](stratum/) (0.1.0) is the earlier v1 harness. It is versioned separately and unchanged by these releases.

## Unreleased: the screen-3 result (2026-09-25, documentation only)

No code changed; the extension is still 1.1.0.

- **Screen 3 confirms a saving** ([results](docs/proposals/long-session-gate-screen3-results.md)). It was the held-out test of 1.1 with `STRATUM_CTX_BUDGET=on`, run on 5 new sealed three-issue sequences × 2 repeats against vanilla OMP.
  - **Numbers:** 0.696× the tokens (U 0.951), 0.758× the cost and 0.911× the wall time. It passed 27 issues against vanilla's 25.
  - **Limits:** it is a weaker test than planned: reused repositories, 2 languages and 5 sequences. It confirms a saving above zero, not the ≥30% class, and one sequence carried 81% of the gap.
- **The turn budget stays opt-in.** In screen 3 it sent 2 wrap-up notes on one issue and never blocked, so the screen says little about the budget itself. Making it the default waits for two things: a fix for OMP background jobs that wake the agent after its report, and a new check.
- **Grader defect, handled under the protocol.**
  - **What went wrong:** two umwelt issues aborted before any test ran, in every run of both arms. The miner had verified with `PYTHONDONTWRITEBYTECODE=1`, and the bundles did not carry it to the grader.
  - **How it was handled:** under the protocol's pre-registered rule, both arms were regraded with that variable, which added 4 passes to each arm and could not change the class. The rule says "before any outcome is computed"; here the automatic report came first, a disclosed deviation in timing. Both reports are kept.
- **README and technical overview** now report the screen-3 result.
- **The README is now a product page.** It leads with the screen-3 result in exact percentages: 30.4% fewer tokens, 24.2% lower cost and 26.6% smaller prompts per call, with 27 of 30 issues solved against 25. Its quick start uses the benchmarked configuration (`STRATUM_CTX_BUDGET=on`). The caveats, the earlier screens and every run stay in the [technical overview](TECHNICAL_OVERVIEW.md) and the results documents.
- **`BUSINESS_README.md` is now `TECHNICAL_V1_HARNESS.md`** (the historical v1 harness), and its checker is `integrations/check-v1-harness-docs.mjs`.

## 1.1.0 (2026-09-25)

1.0 plus an opt-in turn budget. **With the default settings, 1.1 behaves exactly like 1.0:** it registers the same handlers, and a test checks this. The telemetry `start` record reports version 1.1.0 and gains a `budget` field.

### New: turn budget ([`extension/budget.ts`](extension/budget.ts)), opt-in

- **What it does.** It counts model turns per user task with OMP's `turn_start` event, so provider retries and side requests don't count.
  - **Ten turns before the limit,** a one-time note on the newest tool result asks the agent to leave the code consistent, run the relevant tests once, and stop and report.
  - **At the limit,** every tool call is blocked. OMP returns the reason to the model as the tool's error, so the agent can only answer with its report: what it changed, what still fails and what it would try next.
  - **Backstop:** if the model still calls tools on 3 turns after the limit, the run is aborted.
  - **A new user message** starts a fresh budget.
- **Switching it on.** `STRATUM_CTX_BUDGET=on` sets 80 turns; an integer from 20 to 10,000 sets another limit. It is off when the variable is unset or `off`, and any other value falls back to off with a warning. The telemetry records `budget` events (`warn`, `block`, `abort`).
- **Why.** Long explorations of tasks the agent could not solve decided every token sum so far. Offline, over 127 recorded runs (254 issues, all arms):
  - solved issues took a median of 18 turns, and 190 of 191 took at most 50;
  - 26 issues ran past 60 turns, and 1 of them was solved. Together they used 48% of all tokens; their turns after turn 60 alone used 26%;
  - the turns after turn 80 used 17.7% of all tokens.
- **The DEV check** (batch B4, with the rules written before it ran): 6 burned sequences × 2 repeats with the budget at 80, against the earlier runs of the same sequences. All 12 runs finished.
  - **Tokens:** 15.8M per round of the six sequences, against 28.9M for the earlier vanilla runs (0.54×; cost 0.62×), 19.1M for stratum-v2 and 27.3M for 1.0.
  - **Issues passed:** 13.0 of 18 per round, against 14.0 for vanilla and stratum-v2 and 12.0 for 1.0. The pooled count, 26 of 36, cleared the rule's floor of 25.
  - **Where the budget acted:** in 3 of the 12 runs. It blocked both llm-01 runs on the issue that no run has ever solved, and both runs then passed the next two issues. It sent the wrap-up note once, in a pi-01 run. The two reliably solved issues that were lost ended without any budget event.
  - **Attribution:** most of the gap to vanilla came from sequences where the budget stopped nothing. pi-01 alone is 46% of it, and there the budget sent one note to an agent that was already finishing. The controls are earlier runs, so the budget's own share can't be separated from the other levers and from run-to-run variation.
- **Why it is opt-in.** One pre-registered rule failed: at least 90% of blocked tasks had to end within 3 turns of the block, and 1 of the 2 did.
  - **In both runs,** the agent's first reply after the block was its report, with no tool call.
  - **What added the turns:** OMP background jobs that finished afterwards woke the agent again. In one run this added three more turns, one of which tried a tool that was blocked, so the task ended 4 turns after the block.
  - The rule's decision for this case is opt-in, and 1.1 follows it. Details are in the [DEV validation](docs/proposals/stratum-1.0-dev-validation.md), section 8.
- **Limits.**
  - The thresholds were chosen on the same runs that measured them.
  - B4 used burned DEV sequences and earlier runs as controls.
  - In real use, a user may answer a stop with "continue", which gives up the saving.
  - The held-out screen 3 tests the budget next ([protocol](docs/proposals/long-session-gate-screen3-protocol.md)).
- **Tests.** 130 Bun tests, 10 of them new for the budget, in CI on Linux and macOS.

### Documentation and tooling

- **The README is now a short introduction.** The former README is the [technical overview](TECHNICAL_OVERVIEW.md). `BUSINESS_README.md` is marked as describing the historical v1 harness.
- **Report scripts:**
  - `evals/gate_v1/budget_report.py` applies the B4 rules;
  - `evals/gate_v1/screen3_report.py` implements screen 3's decision rule, written before any screen-3 task exists.
- **The batch driver's sleep guard** now also catches a wall clock that steps backwards during a run.

## 1.0.0 (2026-09-25)

The first stable release of the context extension. It is a new directory, [`extension/`](extension/), with the recommended configuration built in. A single `omp -e /path/to/stratum/extension/index.ts` enables it, with no environment variables needed.

Two research snapshots stay in the tree unchanged: [`integrations/ctx/`](integrations/ctx/), the screened stratum-v2 treatment, and [`integrations/ctx-next/`](integrations/ctx-next/), the v3 pilot treatment. Frozen evaluation manifests hash these files, so they are not edited.

### What is on by default

- **Screened in screens 1 and 2:**
  - P1 reasoning control;
  - P2 checkpoint eviction;
  - P3 command-output projection;
  - the batching nudge;
  - the repo card;
  - test hints.
- **Requirement directories in the repo card.** The card names directories that usually hold written requirements (tickets, specs, ADRs, RFCs), such as `docs/tickets/ (70 files)`. Only directories whose files are mostly written documents count.
- **Requirement hits** (new). For each task, a hidden one-line pointer names up to 3 requirement documents that mention the task's compound identifiers, or its ticket ids such as `V2-045`. They are ranked by IDF, found with a fixed-string ripgrep limited to those directories, and marked unverified.

### Off by default

- **Prefix slimming** (`STRATUM_CTX_SLIM`), which was on in both screens. Its removals assume a plain coding session. In a general OMP setup, some of the removed documentation describes capabilities that exist. When enabled, it keeps the schemes of tools that are present (task, MCP, memory, GitHub).
- **Issue boundary** (`STRATUM_CTX_CONFIG={"evictAtUserBoundary": true}`). An extension cannot tell a new task from a follow-up on the same task. Steering and agent-sent messages never count as a new task.
- **Tail guard** (`STRATUM_CTX_TAILGUARD`, experimental). None of its four fires in the DEV pilot was followed by a solve. A pilot run with the guard hit the token cap on a never-solved issue. A later 1.0 run without it did the same, so the guard is not established as the cause.
- **Lexical source briefing** (`STRATUM_CTX_BRIEFING`, experimental). It localised poorly on user-level issue texts.

### Stability

- **All state is per OMP session.**
  - A session switch starts a fresh runtime, or returns to a known one (up to 16 are kept).
  - A new process restores a session's decisions from its state file.
  - A forked session continues from its parent's decisions, so the first call after `/fork` is not a full prompt-cache rebuild.
- **The P1 reasoning cutoff is anchored to its message** (timestamp and first tool-call id):
  - when the host compacts, rewinds or branches the history, the cutoff follows the message once, or lapses if the message is gone;
  - it never reaches into the protected tail;
  - it is then stored again, so later calls stay append-only.

  Earlier versions stored a bare position. That could strip reasoning from the wrong turns after OMP compaction, and it caused a cache break on every call after a rewind. Benchmarks did not exercise either.
- **The repo card is injected until the model context shows it.** A re-emitted `before_agent_start` still delivers it, and a resumed session does not get a second one.
- **Local lookups never block the host.** Test hints, requirement hits and the briefing run ripgrep asynchronously.
  - Each lookup has a deadline, an output cap and `--no-config`.
  - Test hints share a 2.5 s budget per edit.
  - On the benchmark repositories, the hints are identical to the earlier synchronous ones (186 of 186 files).
- **One validated configuration module** ([`extension/config.ts`](extension/config.ts)).
  - Flags accept on/off, 1/0, true/false and yes/no. `STRATUM_CTX=off` is a master switch.
  - Invalid values fall back to the default and are reported as warnings.
  - Working-set overrides are checked: own keys only, numbers finite and ≥ 0, counts whole, protect ≥ 1.
  - A relative archive directory resolves against the session's working directory.
- **A telemetry `start` record** gives the version, the effective configuration and any warnings.
- **Reviews and tests:**
  - Two Codex reviews found 4 issues. An independent adversarial Claude review found 5 major and 10 minor ones. All are fixed except one minor `/move` issue (see [Limitations](TECHNICAL_OVERVIEW.md#limitations) in the technical overview).
  - A simulated 96-turn session with the pilot's settings matches the pilot treatment byte for byte.
  - A Bun suite of 120 tests (up from 75 in ctx-next) runs in CI on Linux and macOS.

### Evidence and limits

See the [technical overview](TECHNICAL_OVERVIEW.md#results) for the measured results and the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md) for the pilots and the release check.

- **Pre-registered held-out screens** tested the stratum-v2 bundle on GLM-5.3-flash in OMP 18.2.9:
  - single tasks: no reduction;
  - long multi-issue sessions: 0.689× the tokens and 0.769× the cost, not confirmed at equal quality.
- **The 1.0 additions** (requirement hits, stability changes) have DEV evidence only.
- **The 1.0 release check** (DEV: 6 burned sequences × 1 against concurrent vanilla) passed its pre-registered rules. 1.0 solved 12 issues against 15 for vanilla; the stop-ship line was −4, and no loss traced to a lever. It showed no token saving: tokens 0.90×, cost 1.00×. One run spent its whole token budget exploring a never-solved issue.

## stratum-v2 (screened; 2026-09-23 to 2026-09-24)

The Heavy Coding Gate treatment, [`integrations/ctx/`](integrations/ctx/) at sha256 `11450574…`.

- **Screen 1** ([results](docs/proposals/heavy-coding-gate-v1-screen-results.md)):
  - single tasks: R_tok 1.121, no reduction;
  - long sessions (secondary): 0.477.
- **Screen 2** ([results](docs/proposals/long-session-gate-screen2-results.md)): long sessions, R_tok 0.689. The outcome is "quality regression" (one issue on one sequence). A post hoc calibration found that gate's false-alarm rate to be about 73% under equal quality. That was our design error, and the outcome stands.

## 0.1.0 (v1)

The Python evidence index, the retrieval plugins for Pi and OMP, and the verified edit/test harness. See the [previous README](docs/README-history.md) and the [claims-integrity audit](docs/audits/2026-09-23-claims-integrity/REPORT.md) before relying on any v1 result.
