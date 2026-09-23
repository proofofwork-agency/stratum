# Oh My Pi plugin check (2026-09-23)

The standalone product gate passed before this plugin evaluation. The installed
Oh My Pi 18.2.9 native extension loader now loads the corrected `integrations/omp.ts`.
Its `stratum_research` and `stratum_expand` tools pass real Python subprocess,
freshness, scope, budget and cancellation checks with zero provider calls
(`bun integrations/smoke.mjs omp <installed-package-path>`).

## Model compatibility and live runs

An OMP invocation naming `gpt-6-sol` selected OpenRouter and returned HTTP 402.
Even `openai-codex/gpt-6-sol` silently selected `gpt-5.6-sol` in the installed
catalog; that call was excluded. A temporary isolated OMP catalog then offered
the exact `openai-codex/gpt-6-sol` identity, but the ChatGPT Codex backend
returned: `The 'gpt-6-sol' model is not supported when using Codex with a
ChatGPT account.` The rejected call reported zero usage. No Astra call was made
at that stage.
The temporary catalog and its local credential database copy were removed
after the probe; the user's OMP configuration was not changed.

This is a provider compatibility limit for **OMP 18.2.0 with the present ChatGPT
account**. Stratum's separate GPT-6 Sol factorial transport did work. OMP's
configured default was `openrouter/openai/gpt-6-sol:high` for these Sol runs; the OMP catalog lists
only OpenRouter for that exact model. An isolated 2,048 output-token override
allowed real GPT-6 Sol calls through OpenRouter without changing the user's
configuration.

The first [frozen six-run comparison](audits/2026-09-23-omp-sol-pair-results.json)
used the same task prompts and `read,grep` built-in tools on both arms, with the
Stratum extension loaded only on the `on` arm. Both arms answered the first two
tasks correctly. The third `off` arm answered correctly; its `on` arm hit HTTP
402 after spending reported usage on earlier tool turns. Crucially, OMP used
only `grep` and `read` in **all six runs**, including the `on` arm. This is a
valid observation of plugin adoption (zero), not evidence of plugin gain.

A separate exploratory GPT-6 Sol call attempted `stratum_research` twice
and answered the Docker preflight question correctly **despite both tool calls
failing** because the OMP adapter placed the abort signal in the wrong argument
position. Its
[protocol](audits/2026-09-23-omp-sol-forced-tool-protocol.json) states that the
prompt and tool set differ from the earlier `off` run, so it is not a matched
cost comparison. A new [active retrieval pair](audits/2026-09-23-omp-sol-active-pair-protocol.json)
was then frozen with the same prompt and model settings. Its first `on` call
was rejected at zero usage: OpenRouter allowed only 890 output tokens against
the requested 2,048. The [receipt](audits/2026-09-23-omp-sol-active-pair-results.json)
retains the failure. No new paid run should be started on that route without
sufficient credit. There is still no measured OMP billed-token, cost,
task-success or end-to-end plugin gain to claim.

## Astra default test and adapter correction

The user later allowed **one** live OMP test with Astra set as the default.
The [frozen protocol](audits/2026-09-23-omp-astra-one-shot-protocol.json) and
[receipt](audits/2026-09-23-omp-astra-one-shot-results.json) show one OMP
session on `openai-codex/gpt-6-astra`: three provider turns, two attempted
`stratum_research` calls, and the correct three Docker flags. The raw tool
events show **both calls failed** with `signal?.addEventListener is not a function`.
The answer came from the model without successful plugin evidence. OMP reported
21,760 total tokens and an estimated $0.098112 cost for that session. This is
failure evidence, not plugin validation.

The user then authorized the full paired test. Its first
[frozen five-pair run](audits/2026-09-23-omp-astra-pair-results.json) exposed
the same adapter defect across all plugin calls. The on arm scored 1/5 from
model fallback; off scored 5/5. Those calls remain in the audit and are not
pooled with the corrected run. The fix passes OMP's abort signal as the third
`execute` argument, as required by the installed runtime, and the native
loader smoke now invokes that exact signature.

## Corrected adapter with compact mounting disabled

The [V2 protocol](audits/2026-09-23-omp-astra-pair-v2-protocol.json) froze five
authored source questions, exact grading, and counterbalanced arm order before
the corrected live calls. Both arms used OMP 18.2.9 and
`openai-codex/gpt-6-astra` at high reasoning. The on arm exposed only the
Stratum research/expand tools; the off arm exposed only OMP `read`/`grep`.
Every call and its tool trace is retained in the
[result receipt](audits/2026-09-23-omp-astra-pair-v2-results.json); the
[summary](audits/2026-09-23-omp-astra-pair-v2-summary.json) includes paired
outcomes and limitations.

| Metric, five tasks | Stratum on | OMP read/grep |
|---|---:|---:|
| Correct answers | 5/5 | 5/5 |
| Wall time, sum | 52.812 s | 68.880 s |
| Provider turns | 14 | 17 |
| Tool calls | 9 | 12 |
| Reported total tokens | 106,774 | 91,745 |
| OMP estimated cost | $0.506308 | $0.503242 |

On this small set, Stratum took **23.3% less wall time**, 17.6% fewer provider
turns, and 25% fewer tool calls. It used **16.4% more reported tokens**, while
the estimated cost was 0.6% higher. Two Stratum expansions selected lines
outside a referenced chunk and failed; the model recovered using fresh
research. Two baseline grep calls also failed before recovery. These are
all-attempt totals, including those calls. Provider cache hits were observed
but not controlled. The questions were authored from this repository and do
not establish general cost or answer-quality gains; the tool sets differ by
design to compare Stratum retrieval against OMP's native file search.

The V2 plugin arm used `--no-tools`. In OMP this disables the built-in `read`
transport needed for compact `xd://` mounting; extension schemas were sent
directly. The first prompt was about 7,100 tokens in the plugin arm versus
4,500 in the baseline. An explicit `--tools stratum_research,stratum_expand`
probe still used 7,071 input tokens; adding `read` to the allowed tools used
4,479 input tokens on the comparable first turn, **36.7% less**. OMP's
`tools.xdev` was enabled. This tool configuration error explains the large
fixed overhead in V2, even though Stratum's tool responses were smaller.

## Compact-tool paired result

The subsequent [V3 protocol](audits/2026-09-23-omp-astra-pair-v3-protocol.json)
froze the same five questions and grading before new calls. Both arms used
OMP 18.2.9, GPT-6 Astra at high reasoning, fresh sessions and the same system
and task prompts. The on arm allowed `read,stratum_research,stratum_expand`,
enabling OMP's compact tool mounting; the off arm allowed `read,grep`.
The model used `stratum_research` on all five on-arm tasks. Full
[per-run receipts](audits/2026-09-23-omp-astra-pair-v3-results.json) and the
[paired summary](audits/2026-09-23-omp-astra-pair-v3-summary.json) retain all
attempts, including one on-arm `read` error and two off-arm `grep` errors.

| Metric, five tasks | Stratum on | OMP read/grep |
|---|---:|---:|
| Correct answers | 5/5 | 5/5 |
| Wall time, sum | 41.245 s | 57.465 s |
| Provider turns | 13 | 17 |
| Tool calls | 8 | 12 |
| Tool response bytes | 15,647 | 24,488 |
| Reported total tokens | 65,594 | 91,635 |
| New input plus output tokens | 33,978 | 39,027 |
| Cache-read tokens | 31,616 | 52,608 |
| OMP estimated cost | $0.387796 | $0.473638 |

For these five authored questions, Stratum used **28.4% fewer reported total
tokens**, 12.9% fewer new input-plus-output tokens, and 39.9% fewer cache-read
tokens. Estimated cost was 18.1% lower and wall time 28.2% lower. One
`adapter-cwd` task was worse with Stratum (27,448 vs 22,308 tokens) after
four tool calls, so this is not a per-task guarantee. Cache hits and latency
were not controlled, OMP costs are estimates, and this small development set
does not establish a general savings percentage or coding quality gain.

For OMP CLI comparisons, keep `read` in the allowed tool list when using this
extension, for example `--tools read,stratum_research,stratum_expand`. Avoid
`--no-tools` for the plugin arm: it disables OMP's compact tool transport and
can increase provider tokens before any evidence is returned.

## Native tool measurement

After the standalone gate, a frozen four-query real-source check loaded the
extension through OMP's native loader and called `stratum_research` directly.
The receipt is [JSON](audits/2026-09-23-omp-plugin-tool-bench.json); the replay
script is [`evals/omp_plugin_tool_bench.mjs`](../evals/omp_plugin_tool_bench.mjs).

| Observation | Result |
|---|---:|
| Required evidence found | 3/4 |
| Plugin response bytes, four calls | 15,436 |
| Full oracle-file bytes, four files | 71,396 |
| Response reduction against those full files | 78.38% |
| Four plugin call wall time | 269.7 ms |
| Index build wall time | 164.1 ms |

The missed `cli-catalog` query remains in the receipt. The comparator already
knows the correct file and reads it whole; OMP could select smaller excerpts.
This measurement shows a smaller tool response in three successful lookups,
with indexing and subprocess overhead. The compact-tool paired model result above
is the relevant end-to-end development comparison.
