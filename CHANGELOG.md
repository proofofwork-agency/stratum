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
  - prefix slimming;
  - the batching nudge;
  - the repo card;
  - test hints.
- **Issue boundary** (new default; was an opt-in in ctx-next). Once a new user task starts, bulky results of earlier tasks can be evicted without aging. Only the last assistant turn before the new task stays protected.
- **Requirement directories in the repo card.** The card names directories that usually hold written requirements (tickets, specs, ADRs, RFCs), such as `docs/tickets/ (70 files)`.
- **Requirement hits** (new). For each task, a hidden one-line pointer names up to 3 requirement documents that mention the task's compound identifiers, or its ticket ids such as `V2-045`. They are ranked by IDF, found with a fixed-string ripgrep limited to those directories, and marked unverified.

### Off by default (experimental)

- **Tail guard** (`STRATUM_CTX_TAILGUARD`). In the combined v3 DEV pilot, it stretched a never-solved issue to 224 turns. The sequence hit its token cap, and the issues after it were starved.
- **Lexical source briefing** (`STRATUM_CTX_BRIEFING`). It localised poorly on user-level issue texts.

### Stability

- **All state is per OMP session.** A session switch starts a fresh runtime or resumes a known one. A new process restores a session's decisions from its state file.
- **The P1 reasoning cutoff is anchored to its message** (timestamp and first tool-call id):
  - when the host compacts or branches the history, the cutoff follows the message, or lapses if the message is gone;
  - it never reaches into the protected tail.

  Earlier versions stored a bare position. That could strip reasoning from the wrong turns after OMP compaction. Benchmarks did not exercise compaction.
- **One validated configuration module** ([`extension/config.ts`](extension/config.ts)). Flags accept on/off, 1/0, true/false and yes/no. `STRATUM_CTX=off` is a master switch. Invalid values fall back to the default and are reported as warnings.
  - Working-set overrides are checked: known keys only, numbers finite and ≥ 0, counts whole.
- **A telemetry `start` record** gives the version, the effective configuration and any warnings.
- **Tests:** a Bun suite of 108 tests (up from 75 in ctx-next). They cover configuration, requirement hits, session isolation and resumption, the anchored cutoff under history changes, and fail-open behaviour on malformed events. CI runs the suite on Linux and macOS.

### Evidence and limits

See the [README](README.md#results) for the measured results and the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md) for the pilots and the release check.

- **Pre-registered held-out screens** tested the stratum-v2 bundle on GLM-5.3-flash in OMP 18.2.9:
  - single tasks: no reduction;
  - long multi-issue sessions: 0.689× the tokens and 0.769× the cost, not confirmed at equal quality.
- **The 1.0 additions** (issue boundary, requirement hits, stability changes) have DEV evidence only.

## stratum-v2 (screened; 2026-09-23 to 2026-09-24)

The Heavy Coding Gate treatment, [`integrations/ctx/`](integrations/ctx/) at sha256 `11450574…`.

- **Screen 1** ([results](docs/proposals/heavy-coding-gate-v1-screen-results.md)):
  - single tasks: R_tok 1.121, no reduction;
  - long sessions (secondary): 0.477.
- **Screen 2** ([results](docs/proposals/long-session-gate-screen2-results.md)): long sessions, R_tok 0.689. The outcome is "quality regression" (one issue on one sequence). A post hoc calibration found that gate's false-alarm rate to be about 73% under equal quality. That was our design error, and the outcome stands.

## 0.1.0 (v1)

The Python evidence index, the retrieval plugins for Pi and OMP, and the verified edit/test harness. See the [previous README](docs/README-history.md) and the [claims-integrity audit](docs/audits/2026-09-23-claims-integrity/REPORT.md) before relying on any v1 result.
