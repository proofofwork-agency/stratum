# Changelog

All notable changes to Stratum. The product is the OMP context extension in [`extension/`](extension/). The Python package in [`stratum/`](stratum/) (0.1.0) is the earlier v1 harness. It is versioned separately and unchanged by these releases.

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
  - Two Codex reviews found 4 issues. An independent adversarial Claude review found 5 major and 10 minor ones. All are fixed except one minor `/move` issue (see Limitations in the README).
  - A simulated 96-turn session with the pilot's settings matches the pilot treatment byte for byte.
  - A Bun suite of 120 tests (up from 75 in ctx-next) runs in CI on Linux and macOS.

### Evidence and limits

See the [README](README.md#results) for the measured results and the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md) for the pilots and the release check.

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
