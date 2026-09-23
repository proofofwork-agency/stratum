# Stratum v2 — research synthesis and design decisions (2026-09-23)

Written by Claude as coordinator. Nothing in this document is a gate result. Sources:
- four research agents: two on the user's own projects, two on the 2024-2026 literature;
- the offline replay of the user's own OMP sessions;
- the first live DEV pair.

Every number is labelled **MEASURED** (with a path), **ESTIMATE** (method stated) or **CLAIMED** (external, unverified by us).

## 1. Where tokens and time go

| Finding | Label | Source |
|---|---|---|
| 98% of processed tokens in real OMP sessions is cached re-sent history; median context is ~125k per call | MEASURED (replay of permitted sessions) | analysis agent C, `scratchpad/agentC/*` |
| The model's own replayed output is ~46% of tokens: reasoning 22.5%, edit arguments 12.3%, other arguments 8.2% | ESTIMATE (per-call attribution) | agent C |
| On a short single-issue task (ts-headless-01, 26 calls), the fixed prefix of system prompt, tool schemas and repo rules is ~65% of tokens | MEASURED | `ds/.bench/runs/dev1-ts-headless-01-vanilla` |
| The prefix held 2.1k tokens per call of operator-machine contamination: a parent `~/projects/AGENTS.md` and a global skills list. Removed by runner hygiene: first prompt 7,823 → 5,554 tokens | MEASURED | `ds/.bench/anatomy/REPORT.md`, `runs/c8-toy-hygiene-vanilla` |
| Per-call provider latency is similar across arms (median 5.8–6.3 s). Wall time is driven by the number of calls and by heavy tool commands the model chooses, such as full test suites | MEASURED (n=1 pair) | `timing_breakdown` on dev1 receipts |
| In coding agents the LLM is 82–83% of runtime and decode is 91–99% of LLM time. Per-call latency tracks output length, not context size | CLAIMED | arXiv 2605.26297, AgentSysBench (arXiv 2608.15127) |

**Implication:** smaller context cuts **tokens and cost** but barely **time**. Speed needs **fewer calls** and **less output**.

## 2. Literature and competitor bar (all CLAIMED; not comparable to our denominators)

- Localization before the first call (FuseSearch, ACL Findings 2026): 41.1 → 31.6 turns, 312 → 223 s, 1,053k → 562k tokens, equal resolve rate (Kimi-K2, SWE-bench Verified, Python only).
- Observation masking beats LLM summarization (JetBrains "Complexity Trap", 2025): masking tool outputs older than 10 turns gave about −50% cost at equal or better solve rate. Thinking models lost points.
- Keeping reasoning in history helps:
  - MiniMax-M2: 69.4 vs 67.2 on SWE-bench Verified;
  - OpenAI GPT-5 reasoning items: Tau-Bench 73.9 → 78.2;
  - Qwen3: +2–5%.
- Append-only history is required on the newest Claude models (Fable 5.1, Opus 5.5 preserved thinking). Edits to earlier tool results invalidate thinking and return a 400 on new accounts.
- Output compression can break edit anchors ("Token Reduction Is Not Cost Reduction", 2026): on a Go set, applicable patches fell from 27/40 to 15/40.
- Competitor measurements:
  - PointFive: RTK −1.3% tokens and −2.7% billed; RTK-ML −38.4% tokens but +6.8% billed; Headroom +48.4% billed.
  - JetBrains RTK trial: +7.6% cost.
- Memory layers on coding tasks (VibeMemBench 2026): Mem0, SimpleMem, MemoryOS and A-MEM failed to beat no-memory in 11 of 12 pairings.

## 3. Design decisions, each deliberated with Codex

- **D1 Gate.** Primary endpoint is total processed tokens. Hard co-gates: no Stratum-only quality loss, cost does not rise, wall time does not rise, and context fill is reported. Hidden oracles, multi-language held-out tasks, a real RTK competitor, and ≥3 repeats for decisions. Deliberations 1 and 3.
- **D2 Architecture.**
  - Cache-aligned working set: sticky, deterministic checkpoints and a break-even rule.
  - Exact recovery via the native `read <archive>:a-b`.
  - Admission-time shaping, which is always cache-safe.
  - Deliberation 2.
- **D3 Runner hygiene** before any claim:
  - scrubbed env and isolated HOME (secrets no longer reachable by model tools);
  - deny-by-default sandbox;
  - neutral workspaces;
  - `--no-skills`;
  - transcripts;
  - split of provider time and tool time.
  - Codex NO-GO, fixed, then GO.
- **D4 Reasoning is kept by default.** Per-call stripping is off. Thinking is cleared only for turns before a committed checkpoint, like compaction. Default protect window: 10 turns. Evidence in §2; Codex GO.
- **D5 Prefix slimming** only removes documentation of capabilities absent in the session (skills, task/scout, MCP, GitHub caches, memory URIs, non-source read modes). Rules and contracts stay verbatim. Codex constraint.
- **D6 Model-awareness (open).** History rewriting (P2) must be disabled for append-only models. The P2 run on the Gate model (GLM-5.3-Flash) is fine.

## 4. What did NOT work, and was dropped

- The lexical briefing localizes poorly on user-level issue texts: 1–2 of 5 DEV tasks have the right file at the top.
  - Offline proxy (commit message as query) Acc@5: headless 0.87, umwelt 0.73, pipe2 0.71, liberate 0.95, meshyr 0.32. Commit messages name files more often than issues do.
  - Definition-site boosting did not improve this and was reverted.
  - The briefing stays OFF by default. `evals/localize_bench.ts` measures it offline.
- Per-call reasoning stripping (the original P1): external evidence of quality loss.
- Early aggressive history rewriting (native shake): +9.2% cost (earlier audit).

## 5. Open questions being measured now

- DEV2b batch (3 tasks × vanilla / stratum-all / stratum-nav × 2 repeats): does slim plus the parallel nudge reduce tokens and calls at equal quality on short tasks?
- Long-session sequences (3 issues per session, being mined): does P2 deliver the replay-estimated −44% on real long sessions?
