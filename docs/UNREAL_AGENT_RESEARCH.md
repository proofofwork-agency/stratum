# Unreal Agent research (2026-09-23)

Source: `../unreal-agent` at `b7c9bf1c5c2fa4127255c07727a7c8413e23944a`, cloned from
<https://github.com/unreallabsai/unreal-agent>. A read-only first pass used
`gpt-5.6-sol`; the conclusions below were checked against source and the
[publisher's benchmark post](https://unreallabs.ai/blog/unreal-agent/).
No Unreal Agent benchmark or provider run was performed here.

## What the cost claim shows

The publisher says *up to 40%* lower cost than Codex. Its published totals give
the following arithmetic reductions; they are benchmark-specific, not a general
30% guarantee.

| Workload | Unreal Agent | Codex | Reduction from reported totals | Quality in the post |
|---|---:|---:|---:|---|
| Terminal-Bench 4.0 | $1,428 | $2,350 | 39.2% | 57.9% vs 57.9% |
| SWE-Atlas Codebase QnA | $936 | $1,303 | 28.2% | 65.8% vs 63.3% |
| DeepSWE 1.1 | $1,367 | $1,633 | 16.3% | 72.4% vs 69.0% |
| Agents' Last Exam | $217 | $292 | 25.7% | 30.0% vs 29.0% full pass |

The post used a different model and reasoning setting from Stratum's current
`gpt-6-sol` study. Its Terminal-Bench Codex figure is a leaderboard baseline;
there are no Codex input/output or turn counts in that row. These results do not
measure Stratum or establish transferable dollar savings. The checked-out
Harbor adapter records provider token totals while explicitly leaving
`cost_usd` unknown (`benchmarks/harbor/src/harness_harbor/trajectory.py`).

## Mechanisms worth testing

1. **Independent work in one model turn.** The system preamble asks the model to
   issue independent tool calls together (`harness/contextbuilder/prompts/preamble.md`).
   The coordinator accepts operation results and new user input through an event
   loop (`harness/coordinator/loop.go`), while serializable operations execute
   separately. This may avoid model turns spent waiting or polling. Stratum's
   first compatible experiment is batching independent, read-only workflow
   stages with the same acceptance tests and all-attempt receipts.
2. **Bounded, recoverable tool output.** `harness/operation/output.go` keeps the
   head and tail of a long result, states the omitted byte count and can point
   to the complete local output. Stratum already clips diagnostic head/tail in
   `stratum/signals.py` and records a full workflow log URI in
   `stratum/workflow.py`; that part needs no copied implementation. The remaining
   experiment is whether a more useful omission count or selective expansion
   improves correct outcomes. A clipped middle may contain the only relevant error.
3. **Stable context prefix and explicit cache accounting.** The context builder
   separates a committed prefix from a staged suffix
   (`harness/contextbuilder/builder.go`). A Stratum experiment can place stable
   instructions/schema ahead of volatile evidence and record observed cache
   hits. Cache savings must be measured from provider receipts, not assumed from
   prompt layout.

## Product decision

Keep this checkout as research only. Do not copy its asynchronous runtime into
the frozen factorial or make it a Stratum dependency. First finish the standalone
oracle boundary and platform gate. Then compare one narrow mechanism at a time
on paired, verified tasks with `gpt-6-sol`, counting failed attempts, cached and
uncached input, output, tool turns, wall time and correct outcomes. No Astra calls
are authorized for Stratum follow-up work.
