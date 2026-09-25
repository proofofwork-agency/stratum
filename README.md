<div align="center">

# Stratum

**Less re-sent context and fewer runaway sessions for AI coding agents.**

Stratum plugs into the [OMP](https://omp.sh) (oh-my-pi) coding agent. On every model call it decides what the agent sends again, and it keeps the tool output it leaves out on disk. It can also stop tasks that run far past the point where tasks normally get solved.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Results](#results-honestly) · [FAQ](#faq) · [Technical overview](TECHNICAL_OVERVIEW.md) · [Changelog](CHANGELOG.md)

![version](https://img.shields.io/badge/version-1.1.0-2f6feb) ![tested with](https://img.shields.io/badge/tested%20with-OMP%2018.2.9-555) ![status](https://img.shields.io/badge/status-research%20release-d97706)

</div>

---

## The problem

A coding agent calls the model many times for one task. Every call sends the system prompt, the tool definitions and **the whole conversation so far** again: every file the agent has read, every search result, every test log. Prompt caching makes these repeats cheaper, but they are still processed and billed.

- **Most of what is sent is a repeat.** In real local OMP sessions, 97.4–97.6% of all processed tokens were cached context sent again ([claims audit](docs/audits/2026-09-23-claims-integrity/REPORT.md)).
- **Most of the waste comes from sessions that go nowhere.** Across 127 of our benchmark runs:
  - 26 tasks ran past 60 model turns, and only one of those was solved;
  - together, those 26 tasks used 48% of all tokens.

## What Stratum does

| Without Stratum | With Stratum |
|---|---|
| Every call re-sends old file views, search results and logs in full. | At checkpoints that pay for themselves, old bulky results become one-line stubs. The text stays on disk, and each stub tells the agent how to read it back. |
| A long test or build log goes into the history as it is. | Output over 6,000 characters is cut to its failures, its summaries and its first and last lines. The full output is archived. |
| The agent spends turns finding the test command, the related tests and the specs. | A short repo card, a test hint after each edit and pointers to matching requirement documents answer this locally, without a model call. |
| A task the agent is not solving can run for more than 200 turns. | **New in 1.1, opt-in** (`STRATUM_CTX_BUDGET=on`): a turn budget asks the agent to wrap up at turn 70 and blocks further tool use at turn 80. The agent reports what works and what still fails, and you decide whether to continue. |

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

## Results, honestly

Every number below comes from our own benchmark, on one model (GLM-5.3-flash with low thinking) in OMP 18.2.9.
- **Held-out** means the tasks were sealed before the test and the decision rules were written down in advance.
- **DEV** means tasks we had already used for development, so those results can guide work but prove nothing.

| Test | Design | Tokens vs plain OMP | Issues solved | What it shows |
|---|---|---|---|---|
| Screen 1: single tasks | held-out, 5 tasks × 2 | 1.12× | equal | No saving on single tasks. |
| Screen 2: long sessions | held-out, 6 three-issue sessions × 2 | **0.69×** (cost 0.77×) | 28 vs 27 | A real saving, but one session lost an issue, so the pre-registered outcome is "quality regression". The saving is not confirmed at equal quality. |
| 1.0 release check | DEV, 6 sessions, run alongside plain OMP | 0.90× (cost 1.00×) | 12 vs 15 | No saving in this check. One run spent its whole token budget on an issue that no run has ever solved. |
| 1.1 with the turn budget on | DEV, 6 sessions × 2, against earlier runs | **0.54×** (cost 0.62×) | 13.0 vs 14.0 per round | About half the tokens on reused tasks, compared with earlier runs. The budget stopped a task in only 2 of the 12 runs, and most of the gap came from sessions where it stopped nothing, so this is not the budget's effect alone. One pre-registered rule failed, so the budget ships opt-in. |
| **Screen 3: long sessions** | held-out, 5 new sealed three-issue sessions × 2 | **0.70×** (cost 0.76×) | **27 vs 25** | **Confirms a saving**, on a weaker test than planned: the repositories were used before, and it covers 2 languages and 5 sessions. The pre-registered bound confirms a saving above zero, not one of 30%. One session carried 81% of the saving; without it the ratio is 0.91×. The turn budget sent 2 wrap-up notes and never blocked. |

**What this means.** On sealed long sessions it had never seen, Stratum 1.1 with the turn budget on used about 30% fewer tokens than plain OMP and solved at least as many issues (27 against 25). That is the first held-out result that confirms a saving at the agreed quality level.
- **The saving is real but uneven.** Its confirmed lower bound is only about 5%, and one session carried most of it.
- **It matches screen 2** (0.69×). In both screens, Stratum's prompts per call averaged about 0.73× plain OMP's, while the number of turns went both ways.
- **It says little about the turn budget.** The budget stepped in on only one task, so it stays opt-in.
- **Single tasks still show no saving,** and the 60–80% saving we set out to reach has not been reached.

Sources: [screen 1](docs/proposals/heavy-coding-gate-v1-screen-results.md) · [screen 2](docs/proposals/long-session-gate-screen2-results.md) · [1.0 and 1.1 DEV checks](docs/proposals/stratum-1.0-dev-validation.md) · [screen 3](docs/proposals/long-session-gate-screen3-results.md)

## Quick start

You need [OMP](https://omp.sh) and ripgrep (`rg`) on your PATH. Stratum was tested with OMP 18.2.9.

```sh
git clone https://github.com/proofofwork-agency/stratum.git   # private repository: ask for access
omp -e "$PWD/stratum/extension/index.ts"
```

That is all: the recommended configuration is the default. To run exactly the configuration that screen 3 confirmed, also set `STRATUM_CTX_BUDGET=on`. Some common settings:

| To | Set |
|---|---|
| Switch Stratum off without removing `-e` | `STRATUM_CTX=off` |
| Turn the turn budget on or off, or set its limit | `STRATUM_CTX_BUDGET=on`, `off`, or a number such as `120` |
| See what Stratum did | Read `stratum-ctx/telemetry.jsonl` in the session's artifacts directory |

Every setting is listed in the technical overview, under [Configuration](TECHNICAL_OVERVIEW.md#configuration).

## Who it is for

- **Developers and teams who run OMP for long, multi-task sessions** and pay per token. That is where Stratum saved tokens, and where the held-out screen 3 confirmed it.
- **Anyone who wants to see where an agent's tokens go.** Stratum writes a telemetry log for every session: what it trimmed, when it checkpointed and when the budget stepped in.

It helps least on short, single tasks. There, the held-out test showed no saving.

## What it is not

- **Not a new agent or model.** It plugs into OMP and changes only what OMP sends to the model.
- **Not a summarizer.** No model call rewrites your history.
- **Not a proven 60–80% saving.** That was the goal, and no test has reached it. The confirmed result is a saving in long sessions, with a point estimate of 30%.
- **Not tested beyond one model.** All the results above come from GLM-5.3-flash in OMP 18.2.9.

## FAQ

**Can the agent still see what Stratum removed?**
Yes, with two exceptions.
- **Recoverable:** each stub names an archived file and the exact `read` call that returns the removed tool output. Long command output is archived in a normalized form.
- **Not recoverable:** reasoning cleared at a checkpoint is not archived.

**Does it break prompt caching?**
It is designed not to. The fixed start of the request never changes. A checkpoint does re-send part of the prompt uncached, so Stratum commits one only when the saving outweighs that cost. On single tasks, cost still rose more than tokens (1.17× cost at 1.12× tokens). See the [limitations](TECHNICAL_OVERVIEW.md#limitations).

**What happens when the turn budget stops a task?**
The budget is off unless you set `STRATUM_CTX_BUDGET=on`. When it stops a task, the agent can no longer call tools. It replies with a short report: what it changed, what still fails and what it would try next. Your next message starts a fresh budget. So a stop is a check-in, not a failure. If you always answer "continue", the budget saves nothing.

**What if Stratum has a bug?**
Every handler fails open, so OMP's own data passes through unchanged. To take Stratum out of the loop entirely, set `STRATUM_CTX=off`.

**Why should I trust these numbers?**
- The held-out screens were pre-registered and ran on sealed tasks.
- Every run is reported, including the negative results above.
- Screen 3's grader turned out to be broken for two issues, and the break was found only after the automatic report. Both sides were then regraded under a rule fixed in advance, and both reports are published. The outcome could not have changed.
- An earlier round of larger savings claims was withdrawn after a [claims-integrity audit](docs/audits/2026-09-23-claims-integrity/REPORT.md).

## Roadmap

- ✅ **1.0:** the stable extension (2026-09-25).
- ✅ **1.1:** the opt-in turn budget (2026-09-25).
- ✅ **Screen 3:** the held-out test of 1.1 with the budget switched on confirmed a saving in long sessions (2026-09-25).
  - Its rules were fixed before any task was built.
  - They were amended once after mining and before sealing: mining formed only 5 sequences in 2 languages, and the screen ran those 5 as a weaker test.
- ⬜ **Background jobs after the agent reports.** OMP's background jobs can wake the agent after its final report. The 1.1 check saw this after a budget stop, and screen 3 after a wrap-up note.
- ⬜ **The budget's default.** It stays opt-in until the background-job wake-ups are fixed and a new check passes the 1.1 rules. Screen 3 could not decide this, because the budget never had to block.

## Learn more

- [Technical overview](TECHNICAL_OVERVIEW.md): every technique, every setting, every result and its caveats.
- [Changelog](CHANGELOG.md)
- [DEV validation of 1.0 and 1.1](docs/proposals/stratum-1.0-dev-validation.md)
- Results of [screen 1](docs/proposals/heavy-coding-gate-v1-screen-results.md), [screen 2](docs/proposals/long-session-gate-screen2-results.md) and [screen 3](docs/proposals/long-session-gate-screen3-results.md), and the [screen-3 protocol](docs/proposals/long-session-gate-screen3-protocol.md)
