# Stratum Context Runtime v2 — architecture draft (input for deliberation 2)

Status: draft by Claude (coordinator). It is not yet deliberated with Codex, and it does not yet include the three analysis agents' findings. Nothing is implemented, and no number in this document is a result.

## Binding goal and constraints

- Primary: ≥60–80% reduction of total processed tokens (sum of provider `totalTokens`, including cacheRead) on heavy, multi-language coding tasks, at equal hidden-test quality.
- Co-gates: recomputed cost does not rise; end-to-end wall time does not rise; peak and mean prompt size go down.
- The mechanism is language-independent and local-first.
- It must beat a real RTK-class competitor.
- Falsification is forbidden (see the Gate v1 draft and deliberation-1 note 787d0e4e).

## Token physics of an agent session (why this design)

For a session of T provider turns: `total ≈ Σ_t C_t`, where `C_t = S + Σ_{i<t} (a_i + b_i)`.
- S: system prompt plus tool schemas
- a_i: assistant tokens in turn i
- b_i: tool-output tokens admitted in turn i

The quadratic term dominates long, heavy sessions. That leaves three levers, and they multiply:

1. **Shrink growth at admission.** Reduce each `b_i` when the tool result is created. This is cache-safe, because only new suffix content changes.
2. **Fewer turns.** Remove round trips: no re-reads of unchanged content, decision-ready outputs, and cheap exact recovery instead of broad re-reads.
3. **Age stale history, cache-aware.** Replace superseded outputs with stubs only at planned, sticky checkpoints, where the savings over the remaining turns exceed the one-time cache rebuild.

External evidence shows the traps:
- RTK-class filters touch only part of the bash output. JetBrains measured a ~3% input ceiling, +13.8% turns and +7.6% cost.
- RTK-ML (−38% tokens) and Headroom raised billed cost (PointFive).
- Our own native "shake" cut tokens 29.8% but raised cost 9.2%.
- Task-aware pruning (SWE-Pruner, 23–54%) and action-preserving compression (CoACT, 33%) keep quality, but stay below our target.

We need all three levers, plus exact recovery, so that quality does not drop.

## Design principles

- **P1 Admission control for every tool.** Every tool result passes through a projector with a budget. This covers read, bash, grep/find/ls, edit/write and unknown tools, not just read.
- **P2 Nothing is lost.** Full outputs go to a durable, content-addressed archive on disk. Every elision can be recovered exactly, by line range, byte window or pattern. Refs survive restarts and are scoped to workspace, session, path and revision.
- **P3 Language-agnostic core.** Use indentation/bracket block structure, lexical relevance (BM25-style over lines/windows) and generic log heuristics. The core needs no parser; per-language enhancers are optional and off by default in the gate.
- **P4 Preserve what the next action needs.** Keep errors, failing tests with their assertion context, matched regions with enclosing block headers, signatures, and real source line numbers (never result-relative ones).
- **P5 Don't pay twice.** A working-set memory tracks what the model has already seen, by file content hash and line regions. An unchanged re-read returns a stub. A changed file returns a diff against the last-seen version plus an outline.
- **P6 Cache discipline.** History is never mutated except at explicit checkpoints, with deterministic, sticky transforms and a break-even rule.
- **P7 Fail-open and observable.** On any projector or archive error, pass the original output through. Log every decision: bytes in and out, ref, reason. Capture usage per provider response.
- **P8 Cheap locally.** Projection is linear-time with caps; set and measure a latency budget per MB, so that local compute cannot eat the speed gain.

## Components

- **C1 Archive.** Content-addressed store under `.stratum/archive/`.
  - Metadata per ref: tool, args, path, source hash at capture, git HEAD, session, turn, sizes.
  - LRU on disk with a large cap; eviction is logged.
  - Resolving an evicted, file-backed ref re-reads the current file and flags it as stale or unchanged.
- **C2 Projectors.** One per tool class:
  - File read: fold by indentation depth into an outline, plus relevant windows, plus head.
  - Command/log: strip ANSI; collapse progress and near-duplicate lines; keep error, failure and summary lines with context; head and tail.
  - Search/list: group by file, show counts, cap per file, rank.
  - Edit/write: minimal confirmation plus a compact diff hunk (suppress the echo).
  - Generic: head and tail plus ref.
- **C3 Objective model.** Relevance terms come from the user task, the latest assistant intent (text before the tool call) and the tool arguments. It adapts per turn instead of freezing on the first prompt.
- **C4 Expand tool.** `stratum_expand(ref, lines | bytes | grep)` returns exact slices with source line numbers. It checks staleness and returns current content with a CHANGED flag when the file has changed. The schema is kept minimal to limit its fixed per-turn cost.
- **C5 Working-set memory.** Re-read dedup and diff-on-change, keyed by path and content hash, scoped to the session. It is safe because the earlier result is still in context (no history rewrite).
- **C6 Checkpoint aging (flagged, stage 3).** Uses the OMP `context` event. At checkpoints, superseded outputs become sticky stubs (ref plus a one-line summary). Examples: reads of files later edited or re-read, test runs superseded by newer runs, old large outputs. A checkpoint fires only if the projected savings exceed the cache-rebuild cost. It is judged on live cost, not on tokens alone.
- **C7 Telemetry and replay harness.** Per-response usage, admitted vs archived bytes, expansions, stale hits, local ms. The offline replay runs over vanilla-delivered outputs and is labeled ESTIMATE only.
- **C8 Host adapters.** The OMP extension comes first (events: `tool_result`, `tool_call`, `context`, `before_agent_start`, `message_end`, `session_before_compact`). Later: pi, Claude Code/Codex/OpenCode via their hook or MCP surfaces.

## Staged DEV plan (live DEV pairs; the held-out set stays sealed)

1. C1 + C2 (all tool classes) + C3 + C4 + C7. Measure admission savings, expansion rate, quality and turns.
2. Add C5. Measure re-read and turn reduction.
3. Add C6 behind a flag. Keep it only if live DEV cost and time go down, not just tokens.
4. Freeze the treatment hash, then run the held-out three-arm screen (vanilla, RTK, Stratum).

## Open questions for deliberation 2

- Q1: budgets and thresholds, fixed or adaptive to the current prompt size.
- Q2: expand ergonomics vs. turn inflation. How much to admit up front so that expansion stays rare.
- Q3: whether C6 goes into v2 at all, given the shake result.
- Q4: reuse the existing Python store/compiler (versioned blobs, freshness checks), or go TS-native inside the extension for latency and zero deps.
- Q5: implementation split. Proposal: Codex owns the OMP integration, C1, C4, C7 and the runner. Claude owns the language-agnostic projector library (C2, C3, C5) with unit tests and the replay harness. Claude reviews Codex's code and Codex reviews Claude's.
