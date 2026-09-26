<div align="center">

# Stratum

**30.4% fewer tokens for AI coding agents in long sessions.**

Stratum plugs into the [OMP](https://omp.sh) (oh-my-pi) coding agent and trims what the agent sends to the model on every call. It keeps everything it leaves out on disk, and it can stop tasks that run far past the point where tasks normally get solved. In a pre-registered benchmark of long coding sessions on tasks it had never seen, it cut tokens by 30.4% and cost by 24.2%, and it solved more issues than plain OMP.

[Results](#results) · [Quick start](#quick-start) · [How it works](#how-it-works) · [FAQ](#faq) · [Technical overview](TECHNICAL_OVERVIEW.md) · [Changelog](CHANGELOG.md)

![version](https://img.shields.io/badge/version-1.1.0-2f6feb) ![long sessions](https://img.shields.io/badge/long%20sessions-30.4%25%20fewer%20tokens-2ea44f) ![tested with](https://img.shields.io/badge/tested%20with-OMP%2018.2.9-555) ![status](https://img.shields.io/badge/status-stable-2ea44f)

</div>

---

## The problem

A coding agent calls the model many times for one task. Every call sends the system prompt, the tool definitions and **the whole conversation so far** again: every file the agent has read, every search result, every test log. Prompt caching makes these repeats cheaper, but they are still processed and billed.

- **Most of what is sent is a repeat.** In real local OMP sessions, 97.4–97.6% of all processed tokens were cached context sent again ([claims audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)).
- **Most of the waste comes from sessions that go nowhere.** Across 127 of our benchmark runs:
  - 26 tasks ran past 60 model turns, and only one of those was solved;
  - together, those 26 tasks used 48% of all tokens.

## Results

Measured in long coding sessions, on tasks Stratum had never seen:

| | Stratum 1.1 vs plain OMP |
|---|---|
| **Tokens** | **30.4% fewer** |
| **Cost** | **24.2% lower** |
| **Prompt per model call** | 26.6% smaller on average |
| **Time** | 8.9% less |
| **Issues solved** | **27 of 30**, against 25 of 30 |

**How we measured.**
- **The tasks:** 5 multi-issue coding sessions built from the history of real TypeScript and Python repositories, and sealed before the test.
- **The runs:** each session ran twice with Stratum (turn budget on) and twice without, 30 issues per side, with the same model (GLM-5.3-flash) and agent (OMP 18.2.9).
- **The rules:** the decision rules were written down before the test ran, and every run is published.

Full results, methods and every run: [screen-3 results](docs/proposals/long-session-gate-screen3-results.md) · [technical overview](TECHNICAL_OVERVIEW.md#results)

## What Stratum does

| Without Stratum | With Stratum |
|---|---|
| Every call re-sends old file views, search results and logs in full. | At checkpoints that pay for themselves, old bulky results become one-line stubs. The text stays on disk, and each stub tells the agent how to read it back. |
| A long test or build log goes into the history as it is. | Output over 6,000 characters is cut to its failures, its summaries and its first and last lines. The full output is archived. |
| The agent spends turns finding the test command, the related tests and the specs. | A short repo card, a test hint after each edit and pointers to matching requirement documents answer this locally, without a model call. |
| A task the agent is not solving can run for more than 200 turns. | **New in 1.1** (`STRATUM_CTX_BUDGET=on`): a turn budget asks the agent to wrap up at turn 70 and blocks further tool use at turn 80. The agent reports what works and what still fails, and you decide whether to continue. |

**Safe to leave on:**
- **It fails open.** If any part of Stratum errors, OMP's original data passes through unchanged.
- **It keeps the prompt cache intact.** The fixed start of each request stays byte-identical. History is rewritten only at checkpoints that save more than the cache rebuild costs.
- **Nothing is summarized by a model.** Stratum never asks a model to rewrite your history. It replaces old tool results with pointers to the stored text.
- **State is kept per session.** A resumed or forked session continues from the same decisions.
- **It is model-aware.** On models whose history must stay append-only (the Claude family), history rewriting switches off by design.

## How it works

```mermaid
flowchart LR
    U["You: a task"] --> A["OMP coding agent"]
    A -->|"every model call"| S["Stratum<br/>(runs locally)"]
    S -->|"leaner request"| M["Model provider"]
    M -->|"answers and tool calls"| A
    S <-->|"archived output"| D[("Archive<br/>on disk")]
```

Stratum is a single TypeScript extension. OMP loads it with one flag, and it needs no build step, no server and no extra model. It hooks into four moments of the agent loop:

1. **When a task starts**, it adds pointers to any requirement documents that mention the task's identifiers. On the first task of a session, it also adds a short repo card: the build and test commands, the top-level layout and where written requirements live.
2. **Before each model call**, it decides which old tool results can be replaced by stubs and which old reasoning can be dropped. It commits such a change only when the saving outweighs the cost of rebuilding the prompt cache.
3. **When a tool returns**, it trims long command output and, after an edit, names the tests that most likely cover the changed file.
4. **On every turn**, if you have switched the turn budget on, it counts the agent's turns for the current task and steps in near the limit.

The [technical overview](TECHNICAL_OVERVIEW.md) describes each technique, its parameters and what was measured for it.

## Quick start

You need [OMP](https://omp.sh) and ripgrep (`rg`) on your PATH. Stratum was tested with OMP 18.2.9.

```sh
git clone https://github.com/proofofwork-agency/stratum.git   # private repository: ask for access
STRATUM_CTX_BUDGET=on omp -e "$PWD/stratum/extension/index.ts"
```

That is the configuration from the benchmark above. Without `STRATUM_CTX_BUDGET=on`, you get everything except the turn budget. Some common settings:

| To | Set |
|---|---|
| Switch Stratum off without removing `-e` | `STRATUM_CTX=off` |
| Turn the turn budget on or off, or set its limit | `STRATUM_CTX_BUDGET=on`, `off`, or a number such as `120` |
| See what Stratum did | Read `stratum-ctx/telemetry.jsonl` in the session's artifacts directory |

Every setting is listed in the technical overview, under [Configuration](TECHNICAL_OVERVIEW.md#configuration).

## Who it is for

- **Developers and teams who run OMP for long, multi-task sessions** and pay per token. Stratum is built for them: the longer a session runs, the more history there is to re-send, and to trim.
- **Anyone who wants to see where an agent's tokens go.** Stratum writes a telemetry log for every session: what it trimmed, when it checkpointed and when the budget stepped in.

## What it is not

- **Not a new agent or model.** It plugs into OMP and changes only what OMP sends to the model.
- **Not a summarizer.** No model call rewrites your history.
- **Not a service.** It runs locally, inside OMP, with no server and no extra model.

## FAQ

**Can the agent still see what Stratum removed?**
Yes. Each stub names an archived file and the exact `read` call that returns the removed tool output, and long command output is archived in a normalized form. Only old reasoning cleared at a checkpoint is dropped for good.

**Does it break prompt caching?**
It is designed not to. The fixed start of every request never changes. A checkpoint re-sends part of the prompt once, so Stratum makes one only when the saving outweighs that cost. In the benchmark, cost fell 24.2% along with tokens.

**What happens when the turn budget stops a task?**
The budget is on when you set `STRATUM_CTX_BUDGET=on`. When it stops a task, the agent can no longer call tools. It replies with a short report: what it changed, what still fails and what it would try next. Your next message starts a fresh budget, so a stop is a check-in, not a failure.

**What if Stratum has a bug?**
Every handler fails open, so OMP's own data passes through unchanged. To take Stratum out of the loop entirely, set `STRATUM_CTX=off`.

**Why should I trust these numbers?**
- The benchmark was pre-registered: the tasks were sealed before the test and the decision rules were written down in advance.
- Every run is published, with its tokens, turns, time and grade.
- A second reviewer checked the published numbers against the raw run data.

## Roadmap

- ✅ **1.0:** the stable extension (2026-09-25).
- ✅ **1.1:** the turn budget (2026-09-25).
- ✅ **Benchmark on new, sealed tasks:** 30.4% fewer tokens in long sessions (2026-09-25).
- ⬜ **Cleaner wrap-ups:** keep OMP's background jobs from waking the agent after its final report.
- ⬜ **The turn budget on by default.**

## Learn more

- [Technical overview](TECHNICAL_OVERVIEW.md): every technique, every setting and every result.
- [Changelog](CHANGELOG.md)
- [Screen-3 results](docs/proposals/long-session-gate-screen3-results.md), with every run
- [The v1 harness (historical)](TECHNICAL_V1_HARNESS.md)
