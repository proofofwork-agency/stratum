# Stratum: technical overview

This is the full technical description: how each technique works, how to configure it, and every measured result with its caveats. For a short introduction, see the [README](README.md).

**A local context runtime for LLM coding agents.** Stratum is an extension for the oh-my-pi (OMP) coding agent. On every model call, it decides what the agent re-sends. It replaces old, bulky tool output with short stubs that point to an exact copy on disk, and it trims long command output as it arrives. It also does small lookups locally, such as the test command, the tests that cover an edited file, and the requirement documents behind a task, so the model spends fewer turns on them.

> **Status, 2026-09-25: Stratum 1.1.** 1.0 was the first stable release of the context extension; 1.1 adds an opt-in turn budget and otherwise behaves exactly like 1.0. "Stable" means a fixed, tested configuration. It fails open on every error and keeps its state per session. It does not mean a proven saving.
>
> - **Long multi-issue sessions: a confirmed saving (screen 3, a weaker test).**
>   - **Design:** 5 new sealed three-issue sequences × 2 repeats, from 3 previously used repositories in TypeScript and Python, on GLM-5.3-flash. The treatment is 1.1.0 with `STRATUM_CTX_BUDGET=on`.
>   - **Tokens:** **0.696×** vanilla OMP, i.e. **30.4% fewer** (bootstrap 95% interval −59% … −5%; U 0.951). Cost was **0.758×** (24.2% lower) and wall time 0.911× (8.9% less).
>   - **Outcome:** it passed 27 of 30 issues against vanilla's 25, so the pre-registered outcome is **"confirms a saving"**. That confirms a saving above zero, not the ≥30% class.
>   - **Caveats:** one sequence carried 81% of the gap; without it, the ratio is 0.912×. After the unlock, a grader defect on two Python issues was found. Both were regraded symmetrically in both arms, as the protocol requires, and the class could not change. See the [screen-3 results](docs/proposals/long-session-gate-screen3-results.md).
> - **1.1's turn budget is opt-in** (`STRATUM_CTX_BUDGET=on`).
>   - **In its DEV check** (6 burned sequences × 2, with earlier runs as controls), 1.1 with the budget on used 15.8M tokens per round of the six sequences, against 28.9M for the earlier vanilla runs: 0.54×, and cost 0.62×.
>   - **Quality:** it passed 13.0 of 18 issues per round, against vanilla's 14.0.
>   - **Attribution:** the budget acted in 3 of the 12 runs, and most of the gap came from sequences where it stopped nothing. The controls are earlier runs, so its share can't be separated.
>   - **Why opt-in:** one pre-registered rule failed. After a block, OMP background jobs woke the agent again, and one blocked task ended a turn past the allowed margin, so the budget ships opt-in. See [the turn budget](#turn-budget-budgetts-new-in-11-opt-in).
>   - **Held-out:** in screen 3 it sent 2 wrap-up notes on one task and never blocked, so screen 3 says little about the budget itself. It stays opt-in.
> - **Screen 2, the screened 1.0 core in long sessions: fewer tokens and lower cost, not confirmed at equal quality.**
>   - The source is the pre-registered screen 2: 6 sealed three-issue sequences × 2 repeats, from 4 repositories in C#, TypeScript and Python, on GLM-5.3-flash.
>   - The screened core of 1.0 (stratum-v2) used **0.689×** the tokens of vanilla OMP (bootstrap 95% interval −42% … −14%) and **0.769×** the cost. Wall time was 0.954×, so no speed-up was shown.
>   - It passed 28 of 36 issues against vanilla's 27. It passed one issue fewer on one sequence, so the pre-registered outcome is **"quality regression"**. See the [post hoc calibration](docs/proposals/long-session-gate-screen2-results.md#calibration-of-the-quality-gate-post-hoc-cannot-change-the-outcome) of that gate.
> - **Single tasks: no reduction.** In screen 1 (5 sealed tasks × 2 repeats), stratum-v2 used **1.121×** the tokens of vanilla (−24% … +36%). Quality was equal.
> - **The 60–80% token target was not met** in any screen.
> - **How 1.0 differs from the screened core** is backed by DEV evidence and code review only. It adds requirement hits and the stability changes. It turns prefix slimming off by default, because slimming can hide capabilities of a general OMP setup. The issue boundary is kept as an opt-in. See [what 1.0 adds](#what-10-adds-to-the-screened-core) and the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md).
> - **The 1.0 release check** ran 6 burned sequences × 1 repeat against concurrent vanilla (DEV).
>   - It passed its pre-registered rules. 1.0 solved 12 issues against vanilla's 15; the stop-ship line was −4. No loss traced to a lever. There was no extension error.
>   - It showed **no token saving**: tokens 0.90×, cost 1.00×. One run explored a never-solved issue until the sequence's 15M token cap.
>
> Sources: [screen-1 results](docs/proposals/heavy-coding-gate-v1-screen-results.md) · [screen-2 results](docs/proposals/long-session-gate-screen2-results.md) · [screen-3 results](docs/proposals/long-session-gate-screen3-results.md) · [changelog](CHANGELOG.md)

## Quick start

You need OMP and ripgrep (`rg`) on PATH. The release was tested with OMP 18.2.9 and Bun 1.3.14. There is no build step: OMP loads the TypeScript entry point directly.

```sh
omp -e /absolute/path/to/stratum/extension/index.ts
```

- **No environment variables needed:** the defaults work as they are. The README's quick start adds `STRATUM_CTX_BUDGET=on`, the configuration screen 3 measured.
- **To switch it off** without removing `-e`, set `STRATUM_CTX=off`.
- **The configuration screen 3 confirmed** is the default plus `STRATUM_CTX_BUDGET=on`.
- **Turn budget (opt-in, new in 1.1).** With `STRATUM_CTX_BUDGET=on`, the agent is asked to wrap up after 70 model turns on one task. At 80, its tool calls are blocked, and it replies with a report of what works, what fails and what it would try next. Your next message starts a fresh budget. An integer sets a different limit.
- **To see what it did,** read `stratum-ctx/telemetry.jsonl` in the session's artifacts directory. When OMP gives no artifacts directory, the files go to `<cwd>/.stratum-ctx/`, which is added to `.git/info/exclude`. The first record gives the version, the effective configuration and any configuration warnings.
- **Every setting** is listed under [Configuration](#configuration).

## What Stratum is

The product is the OMP extension in [`extension/`](extension/) (1.1).

Two research snapshots stay in the repository unchanged, because frozen evaluation manifests hash their files:
- [`integrations/ctx/`](integrations/ctx/) is stratum-v2, the treatment held-out screens 1 and 2 measured;
- [`integrations/ctx-next/`](integrations/ctx-next/) is the v3 pilot treatment.

The repository also holds the earlier Python harness ([`stratum/`](stratum/), 0.1.0): a local evidence index, retrieval plugins for Pi and OMP, and a verified edit/test runner. The extension does not use it.

## Why "Stratum"

The repository doesn't record why this name was chosen. No document or commit message explains it. The word comes from Latin (*stratum*, "something spread out or laid down"). In English a stratum is a layer, plural *strata*. The current design can be read as a set of layers, each with its own rule:

| Layer | What it holds | Rule |
|---|---|---|
| Fixed prefix | System prompt, tool schemas and repo rules. They are re-sent on every call. | Only deterministic edits, so the prefix stays byte-identical and the provider's prompt cache stays valid. |
| Working set | The recent history the model sees. | The last 10 assistant turns are never changed. Older bulky items become stubs only at a checkpoint that pays for itself. |
| Exact archive | Copies of everything that was stubbed or trimmed, on local disk. | Every stub names a `read <path>:a-b` that returns the exact text. |
| Local work | Manifests, file lists and ripgrep. The v1 plugins also use a SQLite FTS5 evidence index. | Computed locally. No test or build is run. |

## How it works

### Where the tokens go

Every provider call re-sends the fixed prefix and the whole history so far. A message that enters history early is therefore paid for again on every later call (see "token physics" in the [v2 architecture draft](docs/proposals/context-runtime-v2-architecture-draft.md)). Measurements:

- In real local OMP sessions (non-steelseed), 97.4–97.6% of total processed tokens is cached, re-sent context ([claims audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)).
- On 20–46-turn DEV sessions, the fixed prefix is about 41% of all processed tokens (offline estimate). History-side mechanisms alone therefore can't save more than about 59% unless the number of turns falls ([screen-1 protocol §7](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)).
- In 6 vanilla DEV runs, history cost splits into file views 43.1%, replayed reasoning 16.4%, `grep` results 13.0%, edit arguments 8.5%, `bash` results 5.1%, `edit` results 3.7% and everything else 10.2%. Across 17 DEV runs, 79% of tokens are spent after the first edit, in edit, test and fix cycles ([v3 measurements](docs/proposals/v3-local-offload-measurements.md)).

```mermaid
flowchart LR
    C["One provider call"] --> P["Fixed prefix: system prompt, tool schemas, repo rules"]
    C --> H["History: earlier assistant turns and tool results"]
    C --> N["Newest tool result"]
    T1["Prefix slimming"] -.-> P
    T2["P1 reasoning cutoff and P2 checkpoint eviction"] -.-> H
    T3["P3 command-output projection and test hint"] -.-> N
    T4["Fewer calls: repo card, test hints, batching nudge"] -.-> C
```

Solid arrows show what every call contains. Dotted arrows show which technique acts on which part.

### Where it hooks into OMP

The extension registers handlers on four OMP extension events ([`extension/index.ts`](extension/index.ts)). Every handler fails open: after any error, the host's original data passes through unchanged. All state (archive, sticky decisions, telemetry, which files got hints) is kept per OMP session and keyed by the session id. The runtime of a session is re-established when OMP switches sessions. A new process restores a session's decisions from its state file.

| OMP event | Handler | Switch (default) | What it does |
|---|---|---|---|
| `before_agent_start` | Repo card, requirement hits, briefing, nudge | `STRATUM_CTX_CARD` (on), `STRATUM_CTX_SPECHITS` (on), `STRATUM_CTX_BRIEFING` (off), `STRATUM_CTX_PARALLEL` (on) | Once per session, adds a hidden (not displayed) message with the repo card. For every task, it adds the requirement-hits pointer when a requirement document mentions the task's identifiers. Appends the fixed batching nudge to the system prompt. Also collects task terms for P3. |
| `context` | Working set (P1 + P2) | `STRATUM_CTX_MODE` = `off`, `p1`, `p1p2` or `full` (full) | Before each provider call, rewrites the message list. Applies the sticky stub decisions and commits a new checkpoint only when it pays for itself. Skipped for append-only (Claude-family) models. |
| `before_provider_request` | Prefix slimming | `STRATUM_CTX_SLIM` (off) | Removes whole lines or sections that document capabilities a plain coding session doesn't use, from tool descriptions and plain-string system prompts. |
| `before_provider_request` | Prefix telemetry | Always on | Logs where each request first differs from the previous one, to check prefix-cache stability. It changes nothing. |
| `tool_result` (edit, write) | Test hint | `STRATUM_CTX_TESTHINT` (on) | Appends one line naming the package and the likely-relevant test files. |
| `tool_result` (bash) | P3 projection | `STRATUM_CTX_MODE=full` | Output longer than 6,000 characters is archived and cut down to failures, summaries, and the first and last lines. |
| `tool_result` (read, bash) | Archive read-back telemetry | Always on | Logs when the agent reads an archived copy back. It changes nothing. |
| `turn_start`, `tool_result`, `tool_call`, `turn_end` | Turn budget | `STRATUM_CTX_BUDGET` (off; `on` = 80) | Counts agent turns per user task. At 70 it appends a one-time wrap-up note. From 80 it blocks every tool call, and the reason reaches the model as the tool's error. If the model ignores the blocks for 3 turns, it aborts the run. |

```mermaid
sequenceDiagram
    participant O as OMP agent loop
    participant S as Stratum extension
    participant D as Archive on disk
    participant M as Model provider
    participant T as Tools
    O->>S: before_agent_start (task prompt)
    S-->>O: hidden repo card (first task), requirement hits (each task), batching nudge
    loop every model call
        O->>S: context (full message history)
        S->>D: write exact copies (only when a checkpoint commits)
        S-->>O: working set with sticky stubs
        O->>S: before_provider_request (payload)
        S-->>O: slimmed prefix, same bytes on every call
        O->>M: request
        M-->>O: tool calls
        O->>T: run tool
        T-->>O: result
        O->>S: tool_result
        S->>D: archive long bash output
        S-->>O: projected output or test hint
    end
```

## The techniques

The screens tested these techniques as one bundle, so they don't show which component caused which effect ([screen-1 results](docs/proposals/heavy-coding-gate-v1-screen-results.md), [screen-2 results](docs/proposals/long-session-gate-screen2-results.md)). Under **Evidence**, each entry lists what was measured for that component alone, if anything, and where. The parameter values come from the code. Every technique described here is on by default unless its heading says otherwise.

### P1: reasoning handling ([`working-set.ts`](extension/working-set.ts))

- **What:** replayed reasoning ("thinking" blocks) is kept on every call. Thinking blocks are removed only when a P2 checkpoint commits, and then only from assistant turns before the protected tail (the last 10 assistant turns). The cutoff stays in place afterwards.
- **Why:** replayed reasoning is 16.4% of history cost in the vanilla DEV runs ([v3 measurements](docs/proposals/v3-local-offload-measurements.md)).
- **Safety:**
  - Reasoning is never stripped on an ordinary call. The design cites external evidence that dropping it hurts multi-step tool use ([research synthesis](docs/proposals/stratum-v2-research-synthesis.md), decision D4).
  - Clearing happens only where the cache is rebuilt anyway.
  - Cleared reasoning isn't archived, so it can't be recovered.
  - In 1.0 the cutoff is anchored to its assistant message, by timestamp and first tool-call id. If OMP compacts or branches the history, the cutoff follows that message. If the message is gone, the cutoff lapses and all reasoning is kept. Whatever the stored state says, the protected tail keeps its reasoning. stratum-v2 stored a bare position, which could strip the wrong turns after a compaction.

### P2: checkpoint eviction ([`working-set.ts`](extension/working-set.ts), [`archive.ts`](extension/archive.ts))

- **What:** three kinds of old items can become stubs:
  - **Written views:** a view (`read`, `grep`, `glob`, …) of a file that was written later.
  - **Aged results:** text-only tool results of at least 1,200 characters that are 10 or more assistant turns old.
  - **Old arguments:** string arguments of at least 600 characters in old tool calls, such as edit bodies.

  The last 10 assistant turns, and everything after the oldest of them, are never touched. This is the "protect 10 / age-out 10" window chosen on DEV ([protocol §6](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)). Each stub states the item's size and why it was removed, and names `read <archive path>:1-<lines>` for the exact text.

  **Issue boundary** (opt-in: `STRATUM_CTX_CONFIG='{"evictAtUserBoundary": true}'`). When a new user message starts another task, bulky results and arguments of the earlier tasks no longer need to age.
  - Everything before the new task becomes evictable, except the last `boundaryProtectRecent` assistant turns before it (default 3).
  - Their stubs say "result from an earlier task" and keep the exact archive path. Items that are also old or outdated keep those labels.
  - Steering typed while the agent works, and messages the agent sent itself, don't count as a new task.
  - It is off by default. An extension can't tell a new task from a follow-up on the same task ("that didn't work, try X"), and treating a follow-up as a new task would stub the task's own recent results.
- **Why:** these are the largest history-cost categories: file views 43.1%, `grep` results 13.0% and edit arguments 8.5% ([v3 measurements](docs/proposals/v3-local-offload-measurements.md)).
- **Safety:**
  - Nothing is evicted unless its archive write succeeded.
  - Results with images or other non-text blocks are never evicted.
  - A view counts as outdated only if its file was written later. A re-read doesn't count, because a later read may be only a summary.
  - Decisions are sticky and are taken only at checkpoints that pay for themselves (see [Memory management](#memory-management)).
  - P2 is off for append-only models.
- **Evidence:**
  - **DEV, offline replay.** Replaying the real eviction code over 6 vanilla DEV transcripts saved 18.6% of total tokens with the frozen settings, with 4 checkpoints. That is an upper bound, because a replay can't see the re-reads that eviction would cause ([v3 measurements](docs/proposals/v3-local-offload-measurements.md)).
  - **Screen 1.** stratum-v2 committed 8 checkpoints over its 10 single-task runs, and uncached input + output rose (ratio 1.503). That is the likely reason cost rose more than tokens ([results](docs/proposals/heavy-coding-gate-v1-screen-results.md)).
  - **Screen 2.** No stratum-v2 run read back an evicted output ([results](docs/proposals/long-session-gate-screen2-results.md)).
  - **Issue boundary, offline replay.** It added +1.6 percentage points of saved tokens on the screen-2 vanilla traces and +4.7 on the screen-1 sequences. It adds nothing on single tasks ([v3 Stage 0](docs/proposals/v3-stage0-findings.md)).

### P3: command-output projection ([`project-log.ts`](extension/project-log.ts), [`text.ts`](extension/text.ts))

- **What:** P3 applies to `bash` results longer than 6,000 characters (`STRATUM_CTX_LOG_BUDGET`). The output is first normalized: ANSI codes are removed, carriage-return progress rewrites collapsed and trailing whitespace trimmed. The normalized text is archived and then cut down to about the budget:
  - The first 3 and last 12 lines are always kept.
  - Next come the highest-scoring lines, each with a little context. Hard failures score highest (FAIL, ERROR, `panic`, `Traceback`, compiler error codes). Error words weigh more when the exit code is non-zero. Summary counts, warnings, `file:line` references into the workspace, and lines that match task or command terms also score.
  - Progress and download noise, passing-test chatter, and near-duplicate runs of lines score low.

  Each gap is marked with its `read <archive>:a-b` range, and a header gives the total and kept line counts.
- **Why:** the result enters history already small, so it isn't re-sent in full on every later call. The change happens at admission, before the message is first sent, so it can't invalidate the prompt cache.
- **Safety:** every omitted line can be recovered by line number from the archived text. If the archive write fails, the output passes through unchanged. Non-text blocks are kept. The archive holds the normalized output, not the raw bytes, and the header says so.
- **Evidence:** `bash` results are 5.1% of history cost in the vanilla DEV runs ([v3 measurements](docs/proposals/v3-local-offload-measurements.md)). P3 hasn't been measured on its own.

### Prefix slimming ([`slim.ts`](extension/slim.ts), "P4" in the code): off by default in 1.0

- **What:** removes only whole lines or sections that document capabilities the session doesn't have:
  - internal URL schemes (`agent://`, `history://`, `local://`, `mcp://`, `issue://`, `pr://`, `omp://`, `memory://`, and `skill://` when there is no skills catalogue);
  - Task/scout mentions when there is no task tool;
  - read-tool documentation for non-source inputs (SQLite, archives, documents, URLs, ssh, video, images).

  Tool parameter schemas and all rules, contracts and safety text stay verbatim. System-prompt pruning is limited to the internal-URL catalogue section.
- **Why:** the fixed prefix is re-sent on every call.
- **Safety:** slimming is deterministic, so the prefix is byte-identical on every call. System prompts given as block arrays pass through untouched. Every removal is a whole line, so a plain diff audits it.
- **Evidence:** slimming hasn't been measured on its own in the results cited here. Both screens ran it with the restricted tool set read/write/edit/bash/grep/glob.
- **Status in 1.0:** off by default (`STRATUM_CTX_SLIM=on` enables it).
  - **Why off:** in a general OMP setup, some of the removed documentation describes capabilities that exist (the release review found this). Examples are internal URLs that OMP's read tool resolves and read modes for URLs or images.
  - **Kept when detectable:** schemes whose tools appear in the tool list are kept. A task tool keeps the subagent URLs, an MCP tool `mcp://`, a memory tool `memory://`, and a GitHub tool `issue://` and `pr://`.
  - **What it saves:** in a one-call pre-flight it removed about 2,400 characters, roughly 650 tokens per call.

### Parallel-batching nudge ([`index.ts`](extension/index.ts))

- **What:** appends one fixed sentence to the system prompt, telling the model to batch independent `read`, `grep` and `glob` calls into one response.
- **Why:** fewer round trips.
- **Safety:** the sentence is constant, so the prefix stays byte-identical.
- **Evidence:** GLM-5.3-flash rarely issues several tool calls in one turn. In DEV2b that happened in 0–4 turns per run, with or without the nudge ([protocol §7](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)). The nudge has no demonstrated effect on this model.

### Repo card ([`repo-card.ts`](extension/repo-card.ts))

- **What:** before the first model call, the extension injects one hidden message of at most 1,400 characters. It lists build and test commands detected from manifest files:
  - `package.json` scripts, run with bun, pnpm, yarn or npm;
  - pytest configuration, run with `.venv/bin/python` when that exists;
  - `Cargo.toml`, `go.mod`, `.sln`/`.csproj`, and Makefile targets.

  It also shows the top-level layout with file counts and the tip "run only the tests relevant to your change first; full suites can be slow".

  1.0 also names directories that usually hold written requirements (tickets, specs, requirements, ADRs, RFCs, design notes, proposals), at the top level or one level under `docs/`, `doc/` or `documentation/`. For example: "written requirements: docs/adr/ (34 files) · docs/tickets/ (70 files) — a task's expected behaviour may be specified here; include these when searching for its key terms."
- **Why:** it replaces the exploratory turns an agent spends finding test commands and layout. The requirements line exists because of one DEV case: the only lost issue in screen 2. The run that lost it limited its search to `src/` and never read the ticket that specified the behaviour ([screen-2 results](docs/proposals/long-session-gate-screen2-results.md)).
- **Safety:** nothing is executed, and the card says its commands are not verified. The directory walk is bounded and skips symlinks and dependency directories.
- **Evidence:** see test hints. The two were ablated together.

### Test hints ([`test-hints.ts`](extension/test-hints.ts))

- **What:** after a successful edit or write, the extension finds the edited file's package. That is the nearest directory with a manifest such as `Cargo.toml`, `package.json`, `go.mod`, `pyproject.toml` or `*.csproj`. It then ranks the test files that reference the edited module:
  - tests named after the module;
  - tests that mention it qualified by its parent directory, such as `state.incremental` or `proto::frames`;
  - tests that mention the bare name.

  Scope runs narrowest first: colocated tests, then tests inside the package, then consumers in other packages. The extension appends one line, `[stratum test hint: …]`, with at most 5 test files. [`ctx-next`](integrations/ctx-next/) also accepts separate test projects that mirror the package path, a layout common in C# and Java.
- **Why:** it steers the agent to targeted tests instead of slow full suites.
- **Safety:**
  - Everything is local and language-agnostic: manifests, file names and fixed-string ripgrep with timeouts. Nothing is executed.
  - The hint is appended to the newest result at admission, which is cache-safe.
  - A file gets at most one hint per session. Editing a test file gives no hint.
- **Evidence (DEV only):** in the DEV3 ablation on ts-headless-01, runs with the card and hints took 189 s of summed wall time against 965 s without them. Tokens were 370,077 against 974,903, and both arms passed 2/2 ([protocol §6](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)).

```mermaid
flowchart TD
    E["edit or write succeeds"] --> Q1{"First hint for this file in the session?"}
    Q1 -->|no| X["No hint"]
    Q1 -->|yes| Q2{"Is the edited file itself a test?"}
    Q2 -->|yes| X
    Q2 -->|no| P["Package root: nearest manifest, e.g. Cargo.toml, package.json, go.mod, pyproject.toml, .csproj"]
    P --> L["Test files of the repo from a ripgrep file list, cached 30 s"]
    L --> R["Rank: named after the module, then qualified mention, then bare mention"]
    R --> S["Scope: colocated, then own package, then consumers in other packages"]
    S --> H["One-line hint appended to the edit result, none if nothing matched"]
```

### Requirement hits ([`spec-hits.ts`](extension/spec-hits.ts)), new in 1.0

- **What:** for every task, including each later task in a long session, the extension looks up the task's own identifiers in the requirement directories the repo card found. It then adds one hidden line naming at most 3 documents, for example: `[stratum: requirement docs that mention this task (local text search; unverified): docs/tickets/V2-048.md (PRODUCTION_EVIDENCE_MISSING, append_custody_report, RankingSourceReceipt, +8) · … — if one of them specifies this task, read it before editing.]`
  - **Search terms:** only compound identifiers taken from the task text (snake_case, camelCase, qualified names, long CONSTANTS, file names). Single words and common built-in names such as `ValueError` are left out.
  - **Ranking:** documents are ranked by IDF-weighted matches, and a document must share at least two identifiers with the task.
  - **Ticket ids:** a document whose file name carries a ticket id named in the task, such as `V2-045`, always qualifies.
- **Why:** the repo card names requirement directories once per session. This names the document for each task. The motivating case is the lost screen-2 issue: in all six runs of it, the issue passed exactly when the run read the ticket that specified it. The one run where the requirements line alone did not help had searched `src/` only.
- **Safety:**
  - A single fixed-string ripgrep call, limited to the requirement directories, with a 3 s timeout.
  - Nothing is executed. The line says it is unverified.
  - It is appended at the start of the task, so it is cache-safe.
  - Repositories without requirement directories get nothing.
- **Evidence (DEV only):** see [the 1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md). The motivation is a single issue in a single repository.

### Turn budget ([`budget.ts`](extension/budget.ts)), new in 1.1, opt-in

- **What:** a limit on model turns per user task.
  - **Turn 70** (ten turns before the default limit of 80): a one-time note on the newest tool result asks the agent to leave the code consistent, run the relevant tests once, and stop and report.
  - **Turn 80:** every further tool call is blocked. OMP returns the reason to the model as the tool's error, so the agent can only reply with its report: what it changed, what still fails and what it would try next.
  - **Backstop:** if it keeps calling tools on 3 turns after the limit, the run is aborted.

  A new user message starts a fresh budget, so the user decides whether to continue.
- **Why:** runaway sessions on tasks the agent cannot solve decide the token totals. Across 127 recorded benchmark runs (254 issues, every arm):
  - solved issues took a median of 18 model turns, and 190 of 191 took at most 50;
  - 26 issues ran past 60 turns, and only one of them was solved. Together they used 48% of all tokens; their turns after turn 60 alone used 26%;
  - in the 1.0 release check, one such exploration spent a run's whole 15M-token budget.

  The tail guard asked the agent to try another way, and none of its fires was followed by a solve. The budget only ever asks the agent to stop.
- **Safety:**
  - Turns are counted with OMP's `turn_start` event, so provider retries and side requests don't count.
  - The note is appended at admission, which is cache-safe.
  - Blocking uses OMP's documented `tool_call` result. The abort is a last resort.
  - It is off by default. `STRATUM_CTX_BUDGET=on` sets 80 turns, and an integer from 20 to 10000 sets another limit.
- **Evidence:** offline, from the 127 runs above.
  - **The tail:** the turns after turn 80 used 17.7% of all tokens. That is an accounting of the tail, not a measured saving. A real stop changes what happens next, for example which later issues get their turns, so the live saving and any lost solves are unknown.
  - **Late solves:** in the recorded runs, one issue was solved after turn 80: at turn 84. The six other runs that solved it took 14–18 turns.
  - **Overfitting:** the thresholds were chosen on these same runs, so they may be overfitted. Screen 3 barely exercised them (below).
- **DEV check (batch B4, pre-registered rules):** 6 burned sequences × 2 with the budget at 80, against the earlier runs of the same sequences ([DEV validation](docs/proposals/stratum-1.0-dev-validation.md), section 8).
  - **Tokens:** 15.8M per round, against 28.9M for vanilla (0.54×, cost 0.62×), 19.1M for stratum-v2 and 27.3M for 1.0.
  - **Issues passed:** 13.0 of 18 per round, against 14.0, 14.0 and 12.0. The pass-count rule held: 26 of 36, where 24 or fewer would have kept it opt-in.
  - **Where it acted:** it blocked both llm-01 runs on the issue no run has ever solved, and both then passed the next two issues. It sent one wrap-up note, in a pi-01 run. The two reliably solved issues that were lost had no budget event.
  - **The rule that failed:** after a block, the task had to end within 3 turns. In both blocked runs, the agent's first reply after the block was its report. OMP background jobs that finished later woke it again, and one run ended 4 turns after the block. Under the rule written before the check, the budget therefore ships opt-in.
  - **Attribution:** the budget acted in only 3 of the 12 runs. Most of the gap to vanilla came from sequences where it stopped nothing; pi-01 alone is 46% of it. The controls are earlier runs, so the budget's share can't be separated from the other levers or from run-to-run variation.
- **Held-out (screen 3, budget on):** it sent the wrap-up note on one issue, in both treatment runs of seq3-headless-02, and never blocked or aborted ([results](docs/proposals/long-session-gate-screen3-results.md#what-the-turn-budget-did-pre-registered-secondary)).
  - **After the note:** one run finished and passed at turn 79. In the other, the agent reported at once. Background-job notices then woke it for five more turns, and the issue failed, where vanilla solved it twice.
  - **Long issues:** across both arms, 3 of the 4 issue runs that went past 60 turns were solved, against 1 of 26 in the offline basis.
  - **Default:** the screen tells little about the budget, which stays opt-in.

### Lexical briefing ([`briefing.ts`](extension/briefing.ts), [`relevance.ts`](extension/relevance.ts)): off

- **What:** searches with ripgrep for identifiers, quoted strings and file names from the task. It then ranks files by IDF and injects a short `path:line: text` list of at most 5 files, 3 lines each and 1,600 characters.
- **Status:** off in screen 1 and in 1.0, because it localized poorly on user-level issue texts ([protocol §6](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)). P3 also uses the term extraction in `relevance.ts`.

### Tail guard ([`tail-guard.ts`](extension/tail-guard.ts)): off, experimental

- **What:** recognises test runs and failing-test names across common runners. When one test keeps failing within a task, or the task passes 40 turns with a failing last run, it appends one step-back note: re-read the task, and search the whole repository, including docs and specs, for the expected behaviour.
- **Status:** off by default. In the combined v3 DEV pilot, one run with the guard spent 224 turns on a never-solved issue, hit its token cap and starved the two issues after it. A later 1.0 run without the guard hit the cap on the same issue, so the guard is not established as the cause. It stays off because none of its four fires was followed by a solve ([1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md)).

## Memory management

Stratum keeps three kinds of memory apart:

1. **Working set (the prompt).** This is what the model receives on each call: the fixed prefix plus history. The last 10 assistant turns are always complete, and older bulky items may be stubs.
2. **Exact archive (local disk).** Each stubbed or trimmed item is stored as a file named by the sha256 of its text. The files go under the session's artifacts directory (`stratum-ctx/`), or under `<cwd>/.stratum-ctx/`, which is added to `.git/info/exclude`. `STRATUM_CTX_ARCHIVE_DIR` overrides the location. Writes are idempotent, and `index.jsonl` records metadata. A stub names its archive path and line range, and the model reads the text back with OMP's own `read <path>:a-b`. No extra tool schema is added to the prefix.
3. **Sticky decisions (state file).** The list of stubbed items is stored per session in `state-<session>.json`, written atomically. If the file can't be written, the checkpoint is rolled back. When the file is reloaded, any decision whose archive file is missing is dropped, and the full text returns.

**Cache safety.** Providers cache the unchanged prefix of a request. Changing an earlier message makes everything after it uncached once. Stratum follows these rules:

- Admission-time changes (P3, test hints) touch only the newest message, before it is first sent.
- Slimming and the nudge are deterministic, so the prefix is identical on every call.
- History changes only when a checkpoint commits. Because decisions are sticky, the prompt is append-only again after a checkpoint.
- A checkpoint commits only if it pays for itself. Let E be the newly evictable tokens, including reasoning that would be cleared. Let B be the tokens from the first changed message to the end, which are re-sent uncached once. Let N be the expected number of future calls, taken as half the assistant turns so far and at least 1. Let r be the price of uncached input divided by the price of a cache read. r is 5 for GLM-5.3-Flash, at $0.15 against $0.03 per 1M tokens ([audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)). The rule in [`working-set.ts`](extension/working-set.ts) is:

  `commit only if N × E > (B − E) × (r − 1), and E ≥ max(6,000 tokens, 15% of the current prompt)`

  Token counts are estimated from characters (÷ 3.6) and scaled to the provider-reported prompt size of the latest call.
- For each request, telemetry (`telemetry.jsonl` in the archive directory) logs the first message that differs from the previous request, so prefix stability can be checked.

**Model-awareness.** Some models require append-only history: the model id or provider matches Anthropic or Claude-family names. For these models the `context` hook changes nothing, so there is no P1 cutoff and no P2. Admission-time shaping and slimming stay on. `STRATUM_CTX_ALLOW_REWRITE=1` overrides this. The research behind this rule is in the [research synthesis](docs/proposals/stratum-v2-research-synthesis.md) (§2, reported externally and not verified by this project).

The life of a tool result:

```mermaid
stateDiagram-v2
    state "Fresh result, possibly projected by P3" as Fresh
    state "Protected, inside the last 10 assistant turns" as Protected
    state "Evictable" as Evictable
    state "Checkpoint commits" as Checkpoint
    state "Archived stub in the prompt" as Stub
    state "Exact text back in context as a new read result" as Recovered
    [*] --> Fresh
    Fresh --> Protected: enters history
    Protected --> Evictable: outside the window, 1,200+ chars, file written later or 10+ turns old
    Evictable --> Evictable: checkpoint would not pay back
    Evictable --> Checkpoint: saving passes threshold and break-even
    Checkpoint --> Stub: archive write succeeded
    Checkpoint --> Evictable: archive write failed, kept in full
    Stub --> Stub: identical stub on every later call
    Stub --> Recovered: model reads the archive path
    Stub --> Evictable: archive file missing on reload, full text returns
```

## Configuration

Stratum needs no configuration. [Quick start](#quick-start) covers installing it. Every setting is an environment variable read once at startup, in [`extension/config.ts`](extension/config.ts).
- **Flags** accept `on`/`off`, `1`/`0`, `true`/`false` and `yes`/`no`.
- **Invalid values** fall back to the default. They are listed as `warnings` in the telemetry `start` record, and they never stop the agent.

| Variable | Meaning | Default |
|---|---|---|
| `STRATUM_CTX` | Master switch; `off` disables every lever | on |
| `STRATUM_CTX_MODE` | History levers: `off`, `p1` (no eviction), `p1p2` (no P3) or `full` | `full` |
| `STRATUM_CTX_SLIM` | Prefix slimming (was on in the screens) | off |
| `STRATUM_CTX_PARALLEL` | Batching nudge | on |
| `STRATUM_CTX_CARD` | Repo card, with requirement directories | on |
| `STRATUM_CTX_TESTHINT` | Test hints after edits | on |
| `STRATUM_CTX_SPECHITS` | Requirement hits for each task | on |
| `STRATUM_CTX_BRIEFING` | Lexical source briefing (experimental) | off |
| `STRATUM_CTX_BUDGET` | Turn budget per user task: `on` (80 turns), `off`, or an integer 20–10000 | off |
| `STRATUM_CTX_TAILGUARD` | Failing-tail note: `on` (K = 3) or an integer 2–20 (experimental) | off |
| `STRATUM_CTX_TAILGUARD_MODE` | `hybrid` or `streak` | `hybrid` |
| `STRATUM_CTX_ALLOW_REWRITE` | Allow P1/P2 on append-only (Claude-family) models | off |
| `STRATUM_CTX_LOG_BUDGET` | Characters kept per projected command output (> 500) | 6000 |
| `STRATUM_CTX_CONFIG` | JSON overrides of the working-set config | none |
| `STRATUM_CTX_ARCHIVE_DIR` | Directory for the archive, state and telemetry | `<session artifacts>/stratum-ctx`, else `<cwd>/.stratum-ctx` |

`STRATUM_CTX_CONFIG` takes the keys of `WorkingSetConfig` in [`extension/working-set.ts`](extension/working-set.ts), checked against their types.
- **The 1.0 values** are the screened ones: protect 10, age-out 10, a checkpoint threshold of 6,000 tokens or 15% of the prompt, and price ratio 5. The issue boundary is an opt-in: `{"evictAtUserBoundary": true}`, optionally with `"boundaryProtectRecent"`, default 3.
- **Counts must be whole numbers.** `null` or `"Infinity"` means "never" for `keepReasoningLast` and `checkpointMinTokens`.
- **Other providers.** The price ratio 5 is GLM-5.3-flash's: uncached input costs 5 times a cache read. Set `inputToCacheReadPriceRatio` to your provider's ratio.

### Reproducing the screened configuration

Screens 1 and 2 ran stratum-v2, which is kept unchanged in [`integrations/ctx/`](integrations/ctx/). Its `index.ts` matches the frozen sha256 `11450574…` in [screen-1 protocol §10](docs/proposals/heavy-coding-gate-v1-screen-protocol.md). In stratum-v2 every flag defaults to off, so the screens set four of them:

```sh
STRATUM_CTX_SLIM=1 STRATUM_CTX_PARALLEL=1 STRATUM_CTX_CARD=1 STRATUM_CTX_TESTHINT=1 \
  omp -e /absolute/path/to/stratum/integrations/ctx/index.ts
```

On 1.0, `STRATUM_CTX_SLIM=on STRATUM_CTX_SPECHITS=off` comes close to stratum-v2. 1.0 still differs in these ways:
- **The repo card** has a requirements line, and only document-majority directories count.
- **Test hints** also cover mirrored test projects (from ctx-next). They run asynchronously with a 2.5 s budget per edit; on the benchmark repositories they are identical to the synchronous hints.
- **Slimming** keeps the schemes of tools that are present. With the screens' restricted tool set it removes the same lines.
- **Session handling:**
  - the reasoning cutoff is anchored;
  - state is per session, and a forked session continues from its parent's decisions;
  - the card is injected until the model has seen it.

## The Python package (v1)

The package needs Python 3.11+, SQLite with FTS5, and `rg` on PATH. Workflows need POSIX. `stratum-doctor` checks the prerequisites without calling a provider.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[tokens]'
.venv/bin/stratum-doctor                                        # Python, SQLite FTS5, ripgrep
.venv/bin/stratum-doctor --json --require-tokens --require-bun  # tokenizer budgets, Bun
.venv/bin/stratum-doctor --require-docker                       # Docker oracle and python:3.12-slim image
```

Index a scope, then query it or give it to Pi or OMP as retrieval tools:

```sh
.venv/bin/stratum index project /absolute/path/to/project
.venv/bin/stratum --meter cl100k_base research 'Where is token validation implemented?' --scope project --budget 3000
.venv/bin/stratum expand EVIDENCE_REFERENCE --budget 8000

export STRATUM_DB=/absolute/path/to/stratum/.stratum/state.sqlite
export STRATUM_SCOPES=project
export STRATUM_METER=cl100k_base
export STRATUM_MAX_BUDGET=3000
omp -e /absolute/path/to/stratum/integrations/omp.ts             # or integrations/omp-prefetch.ts
pi -e /absolute/path/to/stratum/integrations/pi.ts
```

The plugins use this checkout's `.venv/bin/python`. To use a different interpreter, set `STRATUM_PYTHON` to its absolute path. Set `STRATUM_SEMANTIC=1` to use a prepared local embedding index. The model can't change the database, scopes, interpreter or maximum budget. To run the native-loader smoke tests, which make no provider call:

```sh
cd integrations
npm ci --ignore-scripts --no-audit --no-fund
node smoke.mjs pi
bun smoke.mjs omp /absolute/path/to/installed/@oh-my-pi/pi-coding-agent
bun smoke.mjs omp /absolute/path/to/installed/@oh-my-pi/pi-coding-agent prefetch
```

For the coding harness (`stratum code`, `stratum fix`, the Docker oracle), sessions and workflows, see the [coding guide](docs/CODING_HARNESS.md) and the [previous README](docs/README-history.md).

## Repository map

### `extension/` (Stratum 1.1)

The product: the OMP context extension described above. The entry point is [`index.ts`](extension/index.ts). The modules are:
- [`config.ts`](extension/config.ts): the environment, the defaults and validation;
- [`working-set.ts`](extension/working-set.ts): P1 and P2;
- [`archive.ts`](extension/archive.ts): the exact archive;
- [`project-log.ts`](extension/project-log.ts) and [`text.ts`](extension/text.ts): P3;
- [`slim.ts`](extension/slim.ts): prefix slimming;
- [`repo-card.ts`](extension/repo-card.ts): the repo card;
- [`spec-hits.ts`](extension/spec-hits.ts): requirement hits;
- [`budget.ts`](extension/budget.ts): the turn budget;
- [`rg.ts`](extension/rg.ts): asynchronous, bounded ripgrep for the local lookups;
- [`test-hints.ts`](extension/test-hints.ts): test hints;
- [`relevance.ts`](extension/relevance.ts): term extraction;
- [`briefing.ts`](extension/briefing.ts) and [`tail-guard.ts`](extension/tail-guard.ts): off by default.

The Bun tests are in [`extension/test/`](extension/test/). Changes are listed in the [changelog](CHANGELOG.md).

### `integrations/`

| Path | What it is | Status |
|---|---|---|
| [`ctx/`](integrations/ctx/) | stratum-v2, the treatment screens 1 and 2 measured: `index.ts`, `working-set.ts`, `archive.ts`, `project-log.ts`, `text.ts`, `relevance.ts`, `slim.ts`, `repo-card.ts`, `test-hints.ts`, `briefing.ts`, with Bun tests | Frozen research snapshot (hashed by the screen manifests); use `extension/` instead |
| [`ctx-next/`](integrations/ctx-next/) | The v3 pilot treatment: `ctx` plus mirror-layout test hints, the requirements line, the issue-boundary and activation-gate options, the tail guard and decision telemetry | Frozen research snapshot (hashed by the pilot manifests); its successor is `extension/` |
| [`ctx.prev/`](integrations/ctx.prev/) | Earlier `ctx` snapshot, without the repo card, test hints, model-awareness and prefix telemetry | Reference only |
| [`omp.ts`](integrations/omp.ts) | OMP retrieval plugin: `stratum_research`, `stratum_expand` and `stratum_locate` over the Python evidence index | v1 plugin |
| [`pi.ts`](integrations/pi.ts) | Pi retrieval plugin: `stratum_research` and `stratum_expand` | v1 plugin |
| [`omp-prefetch.ts`](integrations/omp-prefetch.ts) | The `omp.ts` tools, plus a bounded source excerpt before the first turn when the prompt names one indexed file. Editing prefetch and guidance are opt-in (`STRATUM_EDIT_PREFETCH`, `STRATUM_EDIT_GUIDANCE`). | Optional variant; edit modes experimental |
| [`omp-context-elide.ts`](integrations/omp-context-elide.ts) | Shortens old `read`/`grep`/`glob` results in the outgoing request | Experimental. Its pilot used 11.38% more tokens ([record](docs/TOKEN_REDUCTION_EVAL.md)), and it is not enabled |
| [`omp-result-virtualize-dev.ts`](integrations/omp-result-virtualize-dev.ts) | Keeps large `read` results in process memory and adds a `stratum_result_expand` tool | Development prototype; not for persistent sessions |
| [`omp-rtk-adapter.ts`](integrations/omp-rtk-adapter.ts) | Rewrites bash commands through pinned RTK v0.49.0 for the competitor arm, with an audit log | Benchmark tool; hard-coded bench paths |
| [`bridge.mjs`](integrations/bridge.mjs) | Process boundary for the plugins. Validates operator configuration and runs `python -m stratum` with a timeout, an output cap and abort handling | Shared |
| [`smoke.mjs`](integrations/smoke.mjs) | Native-loader smoke test for the Pi and OMP plugins, with a real Python subprocess and no provider call | Test tool |
| [`check.py`](integrations/check.py) | Runs the Python unittest suite and writes a JSON receipt with counts and source hashes | Test tool |
| [`check-v1-harness-docs.mjs`](integrations/check-v1-harness-docs.mjs) | Parses the mermaid blocks in `TECHNICAL_V1_HARNESS.md` and checks its local links | Docs tool |

### `stratum/` (Python package `stratum-context-runtime` 0.1.0)

The ctx extension doesn't use this package. It is the v1 standalone harness (experimental as a whole) and the backend of the retrieval plugins. Console scripts: `stratum`, `stratum-doctor`, `stratum-impact`, `stratum-impact-verify`, `stratum-oracle-verify`, `stratum-oracle-fix`.

| Module | What it does | Status |
|---|---|---|
| `cli.py` | JSON CLI and a small MCP stdio server: `index`, `embed`, `research`, `expand`, `locate`, `prefetch`, `discover`, `bundle`, `ingest`, `workflow`, `session`, `code`, `fix`, `status`, `report`, `apply-candidate`, `serve` | v1 |
| `store.py` | Versioned sources with a bounded SQLite FTS5 lexical index | v1 |
| `compiler.py` | Compiles fresh, budgeted evidence into a self-contained request | v1 |
| `session.py` | Bounded, stateless model turns with a local journal; no transcript replay | v1 |
| `workflow.py` | Durable serial stage scheduler, bounded commands and JUnit gates | v1 |
| `coding.py` | Candidate-copy edit/test/repair runner with explicit promotion (not an OS sandbox) | v1 |
| `locate.py` | `locate`, `prefetch`, `discover` and `bundle` over fresh indexed files | v1 |
| `dependencies.py`, `signals.py`, `locations.py` | Bounded Python import hints, JUnit failure evidence and failure-location hints | v1 |
| `witness.py` | Contiguous source excerpts for retained claims (session `decision_evidence`) | v1, off by default |
| `semantic.py` | Optional local embeddings (FastEmbed) with an exact vector scan | Optional `[semantic]` extra |
| `patches.py` | Strict unified hunks, with no offset or fuzz | Experimental (`--edit-format unified`) |
| `compact.py` | Request-local short IDs in place of hashes | Experimental, opt-in |
| `exact_edits.py` | Applies explicit fenced old/new replacements without a model call | Narrow ([audit](docs/audits/2026-09-23-claims-integrity/REPORT.md), claim 3) |
| `model.py` | Explicitly configured JSON chat HTTP adapter (DeepSeek target), one attempt | v1 |
| `codex_adapter.py` | Existing-login Codex CLI transport; tool use rejected | For experiments |
| `omp_adapter.py`, `agent_coding.py`, `omp_direct.mjs`, `omp_guarded.mjs`, `omp_duplicate_op.mjs` | Restricted OMP SDK coding routes and validation of their events | Experimental |
| `omp_guarded_v21_dev.mjs`, `omp_guarded_v22_dev.mjs` | Development variants of the guarded agent | Experimental, DEV |
| `accounting.py`, `lease.py`, `core.py` | Usage reports (unknown stays unknown), a POSIX workspace lease, and shared IDs and budgets | v1 |
| `doctor/` | `stratum-doctor`, the local prerequisite probes | Tool |
| `impact/` | Test ordering from changed paths, plus shadow verification with the full suite as oracle | Experimental |
| `oracle/` | Parent-owned Docker verification for Python function catalogs and command cases; `stratum fix` | v1 |

### `evals/` and `tests/`

- [`evals/gate_v1/`](evals/gate_v1/) is the Gate v1 harness:
  - `runner.py` freezes, unlocks, runs sandboxed OMP sessions and grades them with hidden oracles.
  - `dev_batch.py` runs seeded, sequential batches with the §9 retry.
  - `metrics.py` handles provider-event accounting, paired summaries and the cluster bootstrap.
  - `screen_report.py` and `screen2_report.py` are the frozen analyses.
  - `compare_pair.py` and `dev_summary.py` are DEV diagnostics, and `regrade.py` is the disclosed offline regrade.

  The harness is macOS-specific (`sandbox-exec`) and expects the `ds/.bench` layout.
- [`evals/gate_v1/pilot_report.py`](evals/gate_v1/pilot_report.py) compares DEV pilots against historical screen-2 controls and applies the pilot stop rule.
- [`evals/replay/p2replay.ts`](evals/replay/p2replay.ts) replays P2 offline over DEV transcripts. [`evals/replay/decision_replay.ts`](evals/replay/decision_replay.ts) reconstructs the kinds of eviction decisions.
- The other files in `evals/` are v1-era pilot scripts and receipts, summarized in [`docs/TOKEN_REDUCTION_EVAL.md`](docs/TOKEN_REDUCTION_EVAL.md).
- `tests/` holds the Python tests. `extension/test/`, `integrations/ctx/test/` and `integrations/ctx-next/test/` hold the Bun tests.

## How we test: Heavy Coding Gate v1

New claims come only from the Heavy Coding Gate. It uses hidden oracles that no arm ever sees, the same feedback for all arms, a multi-language held-out set and a real competitor arm, RTK v0.49.0 ([audit, consequence 3](docs/audits/2026-09-23-claims-integrity/REPORT.md)). The screen-1 procedure was pre-registered and hash-frozen before any sealed task was opened ([protocol](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)).

```mermaid
flowchart TD
    A["DEV rounds on DEV tasks only"] --> B["Ablation rule written down, then DEV3 runs"]
    B --> C["Treatment config fixed from DEV evidence"]
    C --> D["Freeze manifest: hashes of runner, batch driver, analysis script, ctx modules, arms, prices, RTK"]
    D --> E["Protocol and manifest hashes published to the ledger and ntfy"]
    E --> F["Unlock guard: sealed bundles open only while every bound hash still matches"]
    F --> G["Sealed held-out screen: seeded order, strictly sequential runs, machine load logged"]
    G --> H["Frozen analysis script computes the outcome class"]
    H --> I["Report published whatever the outcome"]
    G -.->|infrastructure failure| J["One retry in the same order position, never for cap hits"]
```

1. **DEV rounds.** The treatment configuration is chosen on DEV tasks only.
2. **Pre-registered ablation.** A rule written before DEV3 decided whether the repo card and test hints would stay. They would be kept only if, on a matched ablation with 2 repeats each, they didn't lower the pass count and didn't raise summed wall time by more than 10%.
3. **Freeze.** A manifest hashes 21 files: the runner, metrics, batch driver and analysis script, the 10 `ctx/*.ts` modules, the three arms, the price snapshot, the RTK binary and adapter, and the RTK smoke task ([protocol §10](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)).
4. **Publish.** The sha256 of the protocol and of the freeze manifest go to the ContextRelay ledger and the operator's ntfy topic before any sealed bundle is opened.
5. **Unlock guard.** `runner unlock` writes a record that binds the protocol, the freeze manifest and every non-task file the manifest hashes. The runner refuses sealed inputs unless `STRATUM_SCREEN_UNLOCK` points to a record whose bound files all still match. Any later change closes the guard again ([`runner.py`](evals/gate_v1/runner.py), tested in [`tests/test_gate_unlock.py`](tests/test_gate_unlock.py)).
6. **Sealed screen.** After the unlock, the bundles are checked against the SHA256SUMS hashes committed in protocol §1. The runs are strictly sequential, in a seeded order. Other processes on the machine are not stopped. Screen 2 logged the machine load every minute as a descriptive covariate.
7. **Frozen analysis.** [`screen_report.py`](evals/gate_v1/screen_report.py) was hashed before unblinding and matches its recorded sha256 `0b440e96…`. It applies the decision rules and the §9 infrastructure rule, and the report is published whatever the outcome.

**Infrastructure rule (§9).** A run can die from the provider (HTTP 5xx or a connection error), the sandbox, the disk or the runner itself. Such a run is retried once, immediately, in the same order position. A cell is scored on its first valid attempt. If the retry also fails, the task × repeat pair is dropped for all arms and disclosed. Hitting a cap (turns, tokens, cost, wall) or producing a broken patch is a normal failure and is never retried. A regrade can fix a grader defect but can't turn a capped or errored run into a pass.

**Screen-1 design** ([protocol §1–§5](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)):

| | |
|---|---|
| Tasks | 5 sealed single tasks (TypeScript, Python, Rust, C#, Go) and 2 sealed sequences of 3 issues each (Python, TypeScript). There is no JavaScript task, because mining found no valid one under the spec. |
| Task methods | **A:** a real historical fix. The agent starts before the fix, and the fix's own tests are the hidden oracle. **B** (the Rust and Go tasks): a realistic mutation of real code. |
| Arms | **vanilla:** OMP 18.2.9 defaults, tools read/write/edit/bash/grep/glob, `--no-skills`. **rtk:** RTK v0.49.0 through the OMP bash adapter. **stratum-v2:** the ctx extension at the frozen hash. |
| Model | `zai/glm-5.3-flash`, thinking low, in every arm |
| Runs | Single tasks: 5 × 3 arms × 2 repeats = 30. Sequences: 2 × {vanilla, stratum-v2} × 2 repeats. RTK compresses bash output and isn't a memory layer, so it wasn't run on sequences. |
| Caps | Per single task: 120 turns, 5M tokens, $0.75, 2,400 s wall and 600 s for the oracle. Sequences get the same caps × the number of issues. |
| Primary endpoint | R_tok = Σ total processed tokens (stratum-v2) / Σ (vanilla), cache reads included |
| Target | All of: R_tok ≤ 0.40; no task where stratum-v2 passes fewer repeats on the hidden oracle; cost ratio ≤ 1.00; wall ratio < 1.00 |
| Uncertainty | Task-cluster bootstrap (10k resamples, seed 84137). The protocol calls this "a screen, not a product proof": a general claim needs a confirmation set of at least 24 unseen tasks. |
| Isolation | History-free workspace in a neutral root, scrubbed env, isolated HOME, deny-by-default home sandbox, and a warm-up in a separate session that is excluded from task metrics |

Tokens are provider-reported: `totalTokens = input + output + cacheRead + cacheWrite`. The audit found 0 mismatches, and GLM reports `cacheWrite = 0` ([audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)). Cost is recomputed from a frozen price snapshot (protocol §2).

### Unit and integration tests

These counts were observed on 2026-09-25 (macOS, Bun 1.3.14, Python 3.14.7, pytest 9.0.2):

| Command | Result |
|---|---|
| `cd extension && bun test` | 120 pass, 0 fail (12 files, 408 `expect()` calls) |
| `cd integrations/ctx && bun test` | 46 pass, 0 fail (7 files, 167 `expect()` calls) |
| `cd integrations/ctx-next && bun test` | 75 pass, 0 fail (9 files, 253 `expect()` calls) |
| `python3 -m pytest -q -p no:cacheprovider tests/test_gate_unlock.py tests/test_screen_report.py tests/test_screen2_report.py tests/test_dev_batch_retry.py tests/test_sequence_grade.py tests/test_oracle_retention.py tests/test_pilot_report.py tests/test_release_report.py` | 56 passed |

The Bun tests of `extension/` cover:
- **P1 and P2:** default reasoning kept, sticky stubs, break-even, archive failure and reload with a missing archive, the anchored and re-based reasoning cutoff under compaction and rewind, and duplicate anchors;
- **the issue boundary (opt-in):** it ignores steering and agent-sent messages;
- **P3:** pytest, cargo and jest logs, and staying lossless within budget;
- **slimming:** parameters never touched, deterministic output, schemes kept when their tools are present;
- **the repo card:** document-majority requirement directories;
- **requirement hits:** ranking, ticket ids, the user's ripgrep config ignored, paths with newlines;
- **test hints** across languages, the briefing and model-awareness;
- **configuration validation;**
- **sessions:** isolation, resumption and fork inheritance, card delivery (re-emission, resume, append-only models), and fail-open behaviour on malformed events.

The Python tests cover:
- the unlock guard;
- the frozen screen-1 and screen-2 reports (outcome classes and the §9 rule);
- the batch driver's retry rule and its sleep and reboot guard;
- sequence grading and oracle-log retention;
- the DEV pilot and 1.0 release-check reports.

Two other checks cover the v1 harness: the wider Python suite (`.venv/bin/python -m unittest discover -s tests`, or `integrations/check.py` for a JSON receipt) and the [CI workflow](.github/workflows/verify.yml). Neither was re-run for this README.

## Results

### Screen 1 (single tasks): held-out and pre-registered

Source: [screen-1 results](docs/proposals/heavy-coding-gate-v1-screen-results.md).

| Primary endpoint: 5 sealed single tasks × 2 repeats = 10 pairs | stratum-v2 vs vanilla |
|---|---:|
| R_tok (Σ total tokens, cache reads included) | **1.121** (target ≤ 0.40) |
| Task-cluster bootstrap 95% interval, Δ tokens | −23.9% … +36.1% |
| Recomputed cost ratio | 1.172 |
| Wall-time ratio | 0.932 |
| Tasks where stratum-v2 passed fewer repeats (hidden oracle) | none |
| **Pre-registered outcome** | **no reduction** |

Per task (descriptive; the endpoint is the ratio of sums over all tasks):

| Task | Language | Vanilla tokens (2 runs) | stratum-v2 tokens (2 runs) | Ratio | Passes, vanilla / stratum-v2 |
|---|---|---:|---:|---:|---|
| cs-openra-01 | C# | 1,908,569 | 1,861,874 | 0.976 | 2 / 2 |
| go-unrealagent-01 | Go | 202,894 | 112,561 | 0.555 | 2 / 2 |
| py-llm-01 | Python | 1,588,882 | 1,350,200 | 0.850 | 2 / 2 |
| rs-grok-build-02 | Rust | 624,741 | 447,352 | 0.716 | 2 / 2 |
| ts-pi-01 | TypeScript | 3,248,992 | 4,721,082 | 1.453 | 0 / 0 |

All three arms failed ts-pi-01 on the hidden oracle, in all six runs. It is also the largest task, so it dominates the ratio of sums. One stratum-v2 run took 90 turns and 2.99M tokens, while the vanilla runs took 44–46 turns. The protocol allows no post-hoc exclusion, and none is made.

Other pre-registered secondary results (single tasks):

| Secondary | Result |
|---|---|
| vs RTK (10 pairs): R_tok / cost ratio / wall ratio | 1.037 / 1.098 / 1.006 |
| Mean prompt per call, stratum-v2 vs vanilla | 17,681 vs 21,050 tokens (ratio 0.840) |
| Peak prompt ratio | 0.815 |
| Uncached input + output ratio | 1.503. stratum-v2 committed 8 checkpoints over its 10 runs, and each checkpoint re-sends part of the prompt uncached |
| Agent-session time ratio (provider / tools) | 0.927 (0.893 / 1.216); no background waits in either arm |

**Long sessions (secondary endpoint).** In each sequence, 3 issues were given back to back in one session with no reset.

| 2 sealed sequences × 2 repeats = 4 pairs, 2 repositories | stratum-v2 vs vanilla |
|---|---:|
| R_tok | **0.477** |
| Cost ratio | 0.523 |
| Wall-time ratio | 0.317 |
| Agent-session time ratio | 0.284 |
| Background-job wait | 0 s (vanilla: 1,254 s) |
| Mean / peak prompt ratio | 0.743 / 0.730 |
| Issues passed, snapshot and final grades | 3/3 in every run (12/12 per arm) |

The two sequences differed widely, with ratios of 0.275 and 0.716 ([screen-2 protocol §1](docs/proposals/long-session-gate-screen2-protocol.md)). The vanilla agent repeatedly pushed a full test suite into the background and waited for it, and stratum-v2 did not. Test hints are a plausible cause, but the screen tests the whole bundle and doesn't isolate one.

**What screen 1 supports** (from the results document):

- **Supported,** for the bundled treatment: a smaller mean and peak prompt (−16%, −19%) at equal quality. As a secondary endpoint, it also supports a large saving in long multi-issue sessions (−52% tokens, −68% wall).
- **Not supported:** any single-task token reduction, the 60–80% target, or superiority over RTK.
- **DEV didn't replicate.** DEV3 (one run per pair, 5 languages) showed R_tok 0.684, and the held-out tasks show 1.121. GLM's run-to-run variance is ±20–58% per pair, so 5 tasks × 2 repeats can't resolve an effect of this size, and one failing task can swing the sum.

**Integrity.** After the unlock, all 7 sealed bundles matched their committed hashes. There were 38 runs (30 single, 8 sequence) with no infrastructure failures, retries, missing cells, protocol deviations or regrades. The order was seeded (5101 for single tasks, 5102 for sequences). No other benchmark runs, builds or miners ran during the screen. Light offline analyses of DEV transcripts and read-only Codex reviews did run alongside it.

### DEV3 ablation (DEV only; it decided the screen-1 configuration)

The ablation ran on ts-headless-01, the slowest DEV task, with 2 repeats each ([protocol §6](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)):

| | stratum-v2 | Without repo card and test hints |
|---|---:|---:|
| Pass count | 2/2 | 2/2 |
| Summed wall time | 189 s | 965 s |
| Tokens | 370,077 | 974,903 |

The wall-time ratio is 0.196 and the token ratio 0.380. Without the card and hints, both runs pushed the full suite into the background and waited 240 s for it. With them, neither did. Under the pre-written rule, the card and hints were kept. The broader DEV3 context is one run per pair, not a screen result: over 5 language pairs, R_tok 0.684, cost ratio 0.741 and wall ratio 0.822, with no quality regression. The DEV sequence seq-umwelt-02 had R_tok 0.877; vanilla failed it and stratum-v2 passed.

### v3 offline measurements (DEV transcripts only; replays are upper bounds)

Source: [v3 measurements](docs/proposals/v3-local-offload-measurements.md). These are replays, so they can't show how the model's behaviour would change.

| Candidate | Offline estimate | Verdict |
|---|---|---|
| Re-run the last test after each edit | 4 of 576 turns (0.7%) | Dropped |
| Drop a file view once a later read covers it | 0.0% of tool-result history cost | Dropped |
| Generate the exact test command locally | 17 of 117 test commands failed to run, mostly real build errors or false positives. The real waste (a wrong interpreter, 4 times) is already fixed by the repo card | Dropped |
| Age out `grep`/`glob` results after 4 calls instead of 10 | +1.5 pp of total tokens (18.6% → 20.1%) | Built as an opt-in in `ctx-next`, off by default |
| Mirror-layout test hints | The C# DEV run got no hint; the fix names the right test file | Built in `ctx-next`; to be tested live on DEV |
| Prefetch the outline of the next file | At most 21 of 576 turns (3.6%), even with a perfect pick | Dropped unless a ranking beats chance by far |
| Local file localizer for the orientation phase | At most part of the 21% orientation token share | Only after a new offline localization benchmark |

P2 replay of the real eviction code over 6 vanilla DEV transcripts:

| Configuration | Tokens saved | Checkpoints |
|---|---:|---:|
| No eviction (control) | 0.0% | 0 |
| v2 as frozen (protect 10, age-out 10) | 18.6% | 4 |
| v2 + search window 4/4 (`ctx-next` opt-in) | 20.1% | 4 |
| v2 + search window 3/3 | 20.1% | 4 |
| 6/6 (reference) | 23.0% | 4 |

The document concludes that on these traces, history eviction tops out around 18–23% of total tokens. Reaching 60–80% would have to come from fewer turns, not from more eviction.

### Screen 2 (long sessions): quality regression

Screen 2 asked whether the **unchanged** stratum-v2 treatment reduces total tokens in long multi-issue sessions at equal quality, on **new** sealed sequences ([protocol](docs/proposals/long-session-gate-screen2-protocol.md), [results](docs/proposals/long-session-gate-screen2-results.md)). It ran 6 sequences of 3 issues each, from 4 repositories in C#, TypeScript and Python, as vanilla vs stratum-v2 × 2 repeats: 24 scored runs.

| 6 sealed sequences × 2 repeats = 12 pairs | stratum-v2 vs vanilla |
|---|---:|
| R_tok | **0.689** (95% interval −42.3% … −14.2%; U 0.858) |
| Cost ratio | 0.769 |
| Wall-time ratio | 0.954 (interval −25.8% … +13.5%) |
| Mean / peak prompt ratio | 0.726 / 0.733 |
| Uncached input + output ratio | 1.503 |
| Final-patch issues passed | 28/36 vs 27/36; fewer on 1 of 6 sequences (seq2-umwelt-01: 3 vs 4) |

The pre-registered outcome is **"quality regression"**. The quality gate is checked before any token class and allows no sequence where stratum-v2 passes fewer issues. On seq2-umwelt-01 it passed one fewer: one issue in one repeat, on the sequence with the largest token saving (ratio 0.471). The token criteria on their own met the lowest saving class ("confirms a saving", U < 1.00 and wall ratio < 1.00), not the ≥30% or ≥60% classes. Because quality is checked first, that class is not the outcome.

- **Tokens.** Per-sequence token ratios ranged from 0.471 to 0.997. The quality regression still rules out a saving claim at equal quality.
- **Speed.** Screen 1's long-session speed-up (wall ratio 0.317) did not replicate.
- **Failing sequences.** Three sequences were failed by every run of both arms, and they hold 82% of all tokens.
- **The restart.** The Mac restarted during run 16. The chain was re-invoked once, as the protocol allows, and the interrupted run was retried. Both are disclosed in the results document.

### Screen 3 (long sessions): confirms a saving

Screen 3 asked whether Stratum 1.1.0 with its turn budget switched on uses fewer total tokens than vanilla OMP in long three-issue sessions, at a calibrated quality level, on sequences never used before ([protocol](docs/proposals/long-session-gate-screen3-protocol.md), [results](docs/proposals/long-session-gate-screen3-results.md)).
- **Design:** 5 sequences of 3 issues each, from headless and ds_pi (TypeScript) and umwelt (Python), as vanilla vs stratum-1_1 × 2 repeats: 20 scored runs.
- **Why it is weaker than planned:** the repositories were used before, and mining ended short of the planned 6 sequences in 3 languages. Protocol version 3 then ran the 5 formed sequences, a change recorded before sealing.

| 5 sealed sequences × 2 repeats = 10 pairs | stratum-1_1 vs vanilla |
|---|---:|
| R_tok | **0.696**, i.e. 30.4% fewer tokens (95% interval −58.9% … −4.9%; U 0.951) |
| Cost ratio | 0.758 (interval −51.1% … +1.8%) |
| Wall-time ratio | 0.911 (interval −41.2% … +16.7%) |
| Mean / peak prompt ratio | 0.734 / 0.707 |
| Uncached input + output ratio | 1.304 |
| Final-patch issues passed | 27/30 vs 25/30. The quality rule allows up to 3 fewer |

The pre-registered outcome is **"confirms a saving"** (U < 1.00 and wall ratio < 1.00). It is not "≥30%" (U ≤ 0.70) or "≥60%" (U ≤ 0.40).
- **Tokens.** Every sequence used fewer tokens with Stratum; the per-sequence ratios ran from 0.299 to 0.974. seq3-pi-01 carried 81% of the gap, and without it R_tok is 0.912.
  - Summed per sequence, tokens per turn were lower in every sequence (0.61–0.85×). The mean prompt per call was 0.734× overall, though not in every run pair.
  - Turns went both ways: 759 against 798 in total, and 633 against 541 without pi-01.
- **The budget** sent 2 notes on one issue and never blocked, so the screen says little about the budget itself.
- **The grader defect.** Two umwelt issues could not be graded in any run: umwelt's own test setup aborted on Python bytecode that the grading environment let it write.
  - The protocol's grader rule required a regrade in both arms. It raised both arms by 4 passes (from 23 vs 21) and could not change the class.
  - Both reports are kept.

### What 1.0 adds to the screened core

Three things were added to the screened stratum-v2 core for 1.0: the issue boundary, the requirements line and requirement hits, and the stability changes. They were chosen on DEV evidence: offline replays, then live pilots on DEV copies of the burned screen-2 sequences against historical controls, then a release check against concurrent vanilla runs. Each step's decision rule was written down before its results. Details and every run are in the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md). DEV evidence can't support a general claim.

| Step (DEV) | What ran | Result |
|---|---|---|
| Combined v3 pilot | 5 sequences × 2, historical controls | The stop rule fired on llm-01 and pi-01. The llm-01 loss was a run starved by the token cap after a 224-turn issue (tail guard on). pi-01 lost a coin-flip issue |
| v3-lite re-pilot (no tail guard) | 3 sequences × 2 | 10/18 issues, the same as stratum-v2 and vanilla. No cap hit |
| Code review of the release candidate | 2 Codex reviews and 1 independent adversarial review | Codex found 4 issues; the independent review found 5 major and 10 minor ones. All are fixed except `/move`. Slimming and the issue boundary were turned off by default |
| Requirement hits | umwelt-01 × 2 | Issue 2 passed in both runs (5/8 in all earlier runs). The agent opened the hinted tickets in both runs |
| Release check | 6 sequences × 1 against concurrent vanilla | 12 vs 15 issues (−3; the stop line was −4). The transcript checks linked none of the 3 losses to a 1.0 lever: two came from a cap-starved run, one from a hard issue. Tokens 0.90×, cost 1.00×: no saving shown |

Section numbers and every run are in the [1.0 DEV validation](docs/proposals/stratum-1.0-dev-validation.md).

### What 1.1 adds

1.1 adds the opt-in [turn budget](#turn-budget-budgetts-new-in-11-opt-in); with default settings it behaves exactly like 1.0.

| Step (DEV) | What ran | Result |
|---|---|---|
| Offline basis | 127 recorded runs, 254 issues | Solved issues: median 18 turns, 190 of 191 within 50. The turns after turn 80 used 17.7% of all tokens |
| Live smoke | 2 OMP sessions with a limit of 20 | Blocked at 20 with a report at turn 21; wrapped up after the note, at turn 12 |
| Budget check (B4) | 6 sequences × 2, earlier runs as controls | 0.54× the tokens of earlier vanilla runs (cost 0.62×), mostly from sequences where the budget stopped nothing; 13.0 vs 14.0 issues per round. Pass-count and attribution rules held. The stop rule failed (1 of 2 blocked tasks ended within 3 turns), so the budget is opt-in |

Section 8 of the [DEV validation](docs/proposals/stratum-1.0-dev-validation.md) has every run. The held-out test of 1.1 with the budget on is [screen 3](#screen-3-long-sessions-confirms-a-saving).

### Earlier results (before Gate v1): superseded

Before Gate v1, the project reported large savings from small paired pilots ([token-reduction record](docs/TOKEN_REDUCTION_EVAL.md)). On 2026-09-23, a claims-integrity audit re-checked those numbers against raw per-call data ([audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)). Its binding conclusions:

- **No existing result supports a global or heavy-coding token-reduction claim.** The audited pairs were one run per arm, one model and single-language fixtures, and the decision-driving evidence was TypeScript only. Some runs gave the Stratum arm answer-key verifier feedback that the baseline didn't have.
- **Corrections:**
  - The "8/8, −60.75%" structural result is 7/8 without answer-key feedback, and uncached input + output rose 63.2%.
  - The "−72.39%" run used the v16 wheel with an answer-key verifier, and uncached input + output rose 42.9%.
  - The census was 69% steelseed-derived and is withdrawn.
  - The virtualize results (−63.31%, −51.66%) come from best-case synthetic fixtures.
  - "48/48" Sol rows means rows completed; 25/48 tasks succeeded.
- **A token win counts only if** uncached input + output doesn't rise, cost doesn't rise at catalog prices, mean context fill falls, and hidden-test quality holds.

## Limitations

- **No single-task reduction on held-out tasks,** and no advantage over RTK (R_tok 1.037 against RTK).
- **The long-session saving is confirmed only on a weaker test, and only as a saving above zero.**
  - **Screen 3** (5 sequences, 2 languages, reused repositories) confirmed it for 1.1 with the budget on: 0.696×, with U 0.951. One sequence carried 81% of the gap.
  - **Screen 2** measured 0.689× for the 1.0 core but failed its pre-registered quality gate on one issue. See its [post hoc calibration](docs/proposals/long-session-gate-screen2-results.md#calibration-of-the-quality-gate-post-hoc-cannot-change-the-outcome).
  - **Neither showed a confirmed speed-up.** Every screen tested the whole bundle, and no component was isolated.
- **Cost rose more than tokens** on single tasks (cost ratio 1.172, uncached input + output ratio 1.503). The likely reason is that checkpoints re-send part of the prompt uncached.
- **One model and one host.** Every gate run used GLM-5.3-flash (thinking low) in OMP 18.2.9. On append-only (Claude-family) models, P1 and P2 are switched off by design, so the treatment there is a different bundle that hasn't been measured. The checkpoint rule's price ratio (5) is GLM's; other providers should set theirs.
- **The 1.0 additions were tested held-out only inside the bundle.**
  - Screen 3 ran 1.1.0, which includes requirement hits and the stability changes. The issue boundary stays opt-in and was not tested.
  - Requirement hits rest on one motivating issue in one repository, and they act only in repositories with requirement directories.
- **High run-to-run variance.** In DEV, single pairs moved ±20–58% on tokens from model behaviour alone.
- **Ceilings.** The fixed prefix is about 41% of processed tokens on DEV sessions. Eviction tops out around 18–23% in replays, and most turn-saving ideas are capped at ≤4% of turns. Large savings would need fewer turns.
- **A failing task can loop, and loops decide the token sums.**
  - ts-pi-01 took 90 turns in one stratum-v2 run in screen 1.
  - In screen 2, the three never-solved issues took 55% of all tokens.
  - In the 1.0 release check, one run spent its whole 15M-token budget exploring a never-solved issue. The two issues after it never started. Across llm-01 runs, stratum-family arms hit the cap in 2 of 7 runs and vanilla in 0 of 3.
  - By default, Stratum does not stop such loops. 1.1's opt-in turn budget blocks new tool calls from turn 80, and the agent then reports. OMP background jobs can still resume the agent for a few more turns; see [what 1.1 adds](#what-11-adds). An earlier attempt, the tail guard, showed no benefit and is off.
- **The task set:**
  - There is no JavaScript task.
  - The two Method-B tasks are mutations, not historical fixes.
  - Sealing is by commitment.
  - The model's bash has network egress, which is audited only after the fact.
  - All repositories come from one developer's projects ([screen-2 protocol §8](docs/proposals/long-session-gate-screen2-protocol.md)).
- **What can't be recovered.** Cleared reasoning isn't archived. P3 archives the normalized output, not the raw bytes.
- **Portability.** The Gate harness and the RTK adapter assume macOS `sandbox-exec` and the `ds/.bench` layout on the development machine. The extension has no such dependency. Without ripgrep on PATH, test hints and requirement hits silently don't appear.
- **`/move` of a session.** Moving a session to another directory (OMP's `/move`) renames its artifacts directory. The extension keeps writing to, and pointing its stubs at, the old path. This predates 1.0. The workaround is to start a new session after a move.
- **Disk.** The archive keeps exact copies of stubbed and projected outputs for the session's lifetime. Stratum does not prune it. With OMP's artifacts directory it lives and goes with the session. The `<cwd>/.stratum-ctx/` fallback grows until removed.

## Roadmap

- **1.0 and 1.1 are released.** Three pre-registered held-out screens measured them:
  - **single tasks** (screen 1, the 1.0 core): no reduction;
  - **long sessions, the 1.0 core** (screen 2): a saving, not confirmed at equal quality;
  - **long sessions, 1.1 with the budget on** (screen 3): **a confirmed saving**, on a weaker test (reused repositories, 2 languages, 5 sequences).
- **Screen 3 is done** ([results](docs/proposals/long-session-gate-screen3-results.md)).
  - Its [protocol](docs/proposals/long-session-gate-screen3-protocol.md) was fixed before any task was mined and amended once after mining, before sealing. Its quality rule is calibrated: 4 or more fewer passes out of 30 count as a regression.
  - It confirmed a saving above zero (U 0.951), with a point estimate of 30% and 27 against 25 issues passed.
- **The budget's default stays off.** The protocol made the default a separate decision, and screen 3 barely exercised the budget: 2 notes and no block.
  - Before it can become the default, OMP background jobs must stop waking the agent after its report. The 1.1 check saw this after a block, and screen 3 after a note.
  - A new check must then pass the 1.1 (B4) rules.
- **Where the tokens are.** In screen 2, the three issues that no run solved took 55% of all tokens, and their sequences 82%. In the 1.0 release check, one such exploration decided the whole token sum. Trimming history is close to its mechanical ceiling (replays: 18–23% on DEV sessions). Further large savings need fewer turns on tasks the agent cannot solve. The tail guard showed no benefit and is off; 1.1's opt-in turn budget is the current attempt.
- **A 60–80% claim** would need a confirmation set of at least 24 unseen tasks ([screen-1 protocol §5](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)). Nothing measured so far is near that target.

## Documents

- **Stratum 1.0 and 1.1:**
  - [changelog](CHANGELOG.md)
  - [DEV validation of 1.0 and 1.1: pilots and release checks](docs/proposals/stratum-1.0-dev-validation.md)
  - [v3 Stage 0: offline candidates](docs/proposals/v3-stage0-findings.md)
  - [screen-3 protocol (rules fixed before mining)](docs/proposals/long-session-gate-screen3-protocol.md) and its [draft](docs/proposals/long-session-gate-screen3-protocol-draft.md)
  - [screen-3 results](docs/proposals/long-session-gate-screen3-results.md)
- **Gate v1:**
  - [screen-1 protocol (frozen)](docs/proposals/heavy-coding-gate-v1-screen-protocol.md)
  - [screen-1 results](docs/proposals/heavy-coding-gate-v1-screen-results.md)
  - [screen-2 protocol (frozen)](docs/proposals/long-session-gate-screen2-protocol.md)
  - [screen-2 results](docs/proposals/long-session-gate-screen2-results.md)
  - [task spec](docs/proposals/heavy-coding-task-spec-v1.md)
  - [gate draft](docs/proposals/heavy-coding-gate-v1-draft.md)
- **Design:**
  - [v2 architecture draft](docs/proposals/context-runtime-v2-architecture-draft.md)
  - [v2 research synthesis](docs/proposals/stratum-v2-research-synthesis.md)
  - [v3 offline measurements](docs/proposals/v3-local-offload-measurements.md)
- **Integrity:**
  - [claims-integrity audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)
  - [token-reduction record](docs/TOKEN_REDUCTION_EVAL.md), which holds the older results and their correction notice
- **v1 harness** (these predate Gate v1; read their claims together with the audit):
  - [architecture](docs/ARCHITECTURE.md)
  - [coding guide](docs/CODING_HARNESS.md)
  - [roadmap](docs/ROADMAP.md)
  - [product gate](docs/PRODUCT_GATE.md)
  - [OMP plugin check](docs/OMP_PLUGIN_EVAL.md)
  - [technical overview of the v1 harness (historical)](TECHNICAL_V1_HARNESS.md)
- **Previous README:** [kept verbatim](docs/README-history.md)
