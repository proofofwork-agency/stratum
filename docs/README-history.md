> Historical copy of the README as it stood before the 2026-09-23 rewrite, kept verbatim for history; its relative links were written for the repository root and may not resolve from `docs/`.

# Stratum

[Technical overview of the v1 harness, with diagrams and examples](TECHNICAL_V1_HARNESS.md)

[Architecture and implementation map](docs/ARCHITECTURE.md) ·
[Roadmap and validation gates](docs/ROADMAP.md) ·
[Standalone product gate](docs/PRODUCT_GATE.md) ·
[Coding and recovery guide](docs/CODING_HARNESS.md) ·
[Research notes](docs/RESEARCH_NOTES.md) · [Tasks and pause handoff](docs/TASKS.md)

A standalone coding harness that keeps evidence, task state and mechanical work
outside the model transcript, with optional Pi/Oh My Pi retrieval plugins.
Independently implemented; not a fork of Pi or DeepSeek Harness.

**Status: working experimental v1, not a solved global context problem.** It can
research, propose exact edits, run acceptance checks, repair failures, and produce
a verified candidate for explicit application. A small live comparison achieved
3/3 tasks in both arms with 30.1% fewer reported input tokens; this does not prove
general savings or production readiness.

> **Correction notice (2026-09-23).** A coordinator audit re-checked the headline numbers
> against raw usage data: [claims integrity audit](docs/audits/2026-09-23-claims-integrity/REPORT.md).
> Every percentage below comes from authored or synthetic, mostly TypeScript-only small tasks.
> Some of these runs had answer-key verifier feedback in the Stratum arm only. None of them is
> a heavy-coding or global claim. The multi-language held-out
> [Heavy Coding Gate v1](docs/proposals/heavy-coding-gate-v1-draft.md) replaces them as the
> only basis for new claims.
>
> **Heavy Coding Gate v1 held-out screen (2026-09-23): no reduction on single tasks.** On 5 sealed
> tasks in 5 languages × 2 repeats (GLM-5.3-flash), stratum-v2 used 1.12× the tokens of vanilla
> (95% interval −24% … +36%) at equal quality: pre-registered outcome "no reduction"; the 60–80%
> target is not met. In the pre-registered secondary endpoint, 2 long three-issue sessions × 2
> repeats, it used 0.48× the tokens and 0.32× the wall time, with 24/24 issues passed in both arms.
> [Results](docs/proposals/heavy-coding-gate-v1-screen-results.md) ·
> [frozen protocol](docs/proposals/heavy-coding-gate-v1-screen-protocol.md).

### Current work — 2026-09-22

The next proof is a **frozen four-arm live experiment**, not another runtime
feature: substring versus unified edits, each with failure locations off/on.
Twelve authored Python/TypeScript tasks produce 48 planned runs; ten tasks are
multi-file, two are short controls, and two include misleading legacy code.
Acceptance cases are fixed before inference and withheld from model packets.

The user-selected transport is the local OpenCode **codex-delegator** library
using an existing ChatGPT/Codex subscription, with the same requested model and
settings in every arm and a fresh ephemeral thread for each call. This is **not**
a direct-HTTP comparison, a native OpenCode agent-loop benchmark, or a dollar-
savings result. Cache hits are recorded but not experimentally controlled.

The independent GPT-6 Sol study completed all 48 runs with complete reported
usage and a frozen-source audit. Substring remains the default; unified hunks
and `failure_context` remain opt-in. See the
[final Sol audit](docs/audits/2026-09-23-factorial-sol-final.json) and
[task register](docs/TASKS.md#frozen-study-handoff). The older Astra V2 study
stopped at 36/48 and remains separate historical evidence; it will not be
resumed under the current model constraint.

A separate [synthetic verifier-forgery audit](docs/audits/2026-09-22-verifier-forgery.json)
shows the former generic verifier limit: candidate code imported by a same-process
verifier can fabricate passing JUnit cases and exit 0 while remaining incorrect.
The historical frozen study code is unchanged; the audit is not an attack on its
parent-owned heldout grader. The supported CLI now requires the Docker oracle.
An independent [adapter-shadow audit](docs/audits/2026-09-23-adapter-shadow.json)
reproduced candidate code executing on the host in the former `fix` path. The
current CLI starts its adapter outside candidate module resolution and uses
`python -I -m` for the installed adapter.

## What this is

A **harness** is the software around a language model: it supplies context,
controls available actions, executes checks and records outcomes. Stratum is
that surrounding software, not a new model or a replacement for model reasoning.
Its aim is less total work per correctly completed task—not a smaller prompt
that loses the information needed to finish.

Use the standalone harness when Stratum should own the research/edit/test loop.
Use its Pi/Oh My Pi plugins or MCP service when you only want its retrieval tools
inside another host. That host still owns its conversation and execution policy.
DeepSeek is a supported adapter target, not a required architectural dependency.

## How it works

1. Index an explicitly selected scope into a local, versioned evidence store.
2. Compile the goal, requirements, relevant source passages and retained findings
   into a fresh request with a whole-request budget.
3. Ask the configured model for a structured proposal, not an unrestricted shell
   command. Keep full requests, responses and logs locally for audit.
4. Validate citations or edit preconditions against current source versions.
   For coding, execute trusted acceptance checks in a separate candidate copy.
5. Feed bounded failure information into another round if limits permit. Review
   and explicitly apply the candidate when its checks pass.

```mermaid
flowchart LR
    A[Goal and requirements] --> C[Bounded context compiler]
    B[Local evidence and task state] --> C
    C --> D[Configured model]
    D --> E[Validate proposal]
    E -->|Coding edit| F[Candidate copy and tests]
    F -->|Needs repair| B
    F -->|Checks pass| G[Review and explicit application]
    E -->|Research or retained finding| B
```

For example, a failing test can trigger local retrieval of a function and its
Python imports, one proposed edit, and another test execution. Old searches and
long logs do not automatically become the next prompt. Necessary evidence and
the original requirements still must fit; otherwise the run stops explicitly.

Local version checks prove which bytes were observed, not that a model's claim
is true. A research answer remains `answered_unverified`; a passing coding
candidate is supported by the configured checks, not proof of every requirement.

## What runs today

- Local indexing, lexical retrieval and optional local semantic retrieval for
  files, documents and tool snapshots; typed field extraction for oversized JSON.
- Bounded, self-contained requests with content-versioned evidence and citations.
- Durable evidence-backed decisions; changed/deleted evidence invalidates them.
- A session runner that recompiles each turn instead of replaying raw history.
- An edit/test/repair runner with isolated candidate copies, exact versioned edit
  preconditions, protected non-writable files, frozen test snapshots and explicit
  conflict-preserving application. No arbitrary model-generated shell commands.
- A guarded OMP SDK coding mode with candidate-root read/search/edit tools,
  retained model usage, the parent-owned Docker oracle and explicit promotion.
  Its CLI verifier accepts JSON-callable Python catalogs or external Docker
  command-case plans for other languages.
- Opt-in strict multi-hunk edits using numbered evidence, and opt-in bounded
  failure-location retrieval. No delete/rename, fuzzy patches or atomic
  multi-file promotion.
- Deterministic workflow stages, subprocess deadlines, workspace leases and
  test-result gates. Passing gates require an observed process result, executed
  tests, and an unchanged **indexed** source snapshot.
- Native Pi and Oh My Pi research/expand tools; a minimal MCP stdio surface.
- An explicitly configured JSON chat adapter, initially targeting DeepSeek, with
  provider-reported usage and no automatic retries.
- An existing-login Codex CLI transport for JSON proposals, with tool-use
  rejection and CLI-reported usage. This is not a raw model API.

The extensions add retrieval tools. They do **not** replace Pi/OMP's conversation
management or automatically eliminate their history replay. The standalone
session runner owns that separate request-compilation boundary.

**Compaction/autoclear:** the standalone runner already builds a fresh request
instead of replaying a transcript. It preserves the goal, requirements, current
evidence and valid retained findings; it does not erase the audit trail. A fresh
provider thread is not proof of a cold cache. Pi/OMP history replacement and
automatic host clearing are not implemented.

**Execution safety:** `stratum fix` requires an operator-owned Python catalog;
`stratum code` accepts that catalog or an external command-case plan. Both run
candidate code in a restricted Docker container. The adapter starts outside
candidate module resolution, and the guarded SDK agent has no shell tool.
Arbitrary host shell verifiers are not accepted by these CLI commands. A
candidate copy alone is not an OS sandbox. Stratum installs and runs without
Umwelt or any sibling project.

## Quick start

Requires Python 3.11+, SQLite FTS5 and `rg` on PATH. Workflows currently require
POSIX. Run from this directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[tokens]'
.venv/bin/stratum index project /absolute/path/to/project
.venv/bin/stratum --meter cl100k_base research 'Where is token validation implemented?' --scope project --budget 3000
.venv/bin/stratum expand EVIDENCE_REFERENCE --budget 8000
.venv/bin/python -m unittest discover -s tests -v
```

### Run the coding harness

No-provider smoke demo (deliberately uses a deterministic proposal fixture):

```sh
.venv/bin/stratum --db .stratum/demo.sqlite code examples/coding-demo.json \
  --root examples/coding-demo --catalog examples/add-cases.json --run my-demo-001
```

Real inference using an already authenticated Codex CLI:

```sh
.venv/bin/stratum --meter cl100k_base fix 'Fix add(a, b) to return the sum.' \
  --root examples/coding-demo --write arithmetic.py --run my-live-demo-001 \
  --catalog examples/add-cases.json --model gpt-6-sol --budget 3000

# Inspect the returned candidate and patch before applying.
.venv/bin/stratum status my-live-demo-001
.venv/bin/stratum apply-candidate my-live-demo-001
```

The live command consumes model usage. Repeat `--write` for each allowed file and
`--requirement` for acceptance constraints. Use a fresh run ID for
a new execution. Reusing an ID returns its historical record, not fresh tests.
Keep using the same `--db` if you select a nondefault database.

For the configured HTTP provider instead, add
`--model-config /absolute/path/to/model.json`. Neither path reads
another application's credential files. See the [coding guide](docs/CODING_HARNESS.md)
for the full spec, safety boundary, recovery and evaluation details.

### Isolated Python function verification

For a pure Python function with JSON inputs and outputs, put operator-owned
cases **outside** the source directory. Example catalog:

```json
{"module":"arithmetic","function":"add","cases":[
  {"args":[3,2],"kwargs":{},"expected":5},
  {"args":[-1,1],"kwargs":{},"expected":0},
  {"args":[0,0],"kwargs":{},"expected":0}
]}
```

With Docker running, prepare the local image with
`docker pull python:3.12-slim` and run `stratum-doctor --require-docker`.
The `stratum fix` command and its `stratum-oracle-fix` alias perform a Docker
preflight before any model call, require the catalog outside the project, and
use isolated Python module resolution for both the adapter and verifier:

```sh
.venv/bin/stratum-oracle-fix "Fix add(a, b) to return the sum" \
  --root examples/coding-demo --write arithmetic.py \
  --catalog /absolute/path/outside/source/add-cases.json \
  --run isolated-demo-001
```

For other coding settings, `stratum code` accepts an operator spec outside the
source tree. Use the installed Python path with `-I` for a model adapter; the CLI
constructs the oracle verifier from `--catalog`:

```json
{
  "objective": "Fix add(a, b) to return the sum.",
  "writable": ["arithmetic.py"],
  "adapter": ["/absolute/path/to/.venv/bin/python", "-I", "-m", "stratum.codex_adapter", "--model", "gpt-6-sol"],
  "timeout": 90
}
```

```sh
.venv/bin/stratum code /absolute/path/outside/source/spec.json \
  --root examples/coding-demo --catalog /absolute/path/outside/source/add-cases.json \
  --run isolated-demo-001
```

The oracle withholds expected values from the container, mounts only the
candidate directory read-only, denies networking, drops Linux capabilities and
writes JUnit in the host parent process. It refuses a missing local image or
Docker daemon. The known forged-JUnit candidate fails this path in a local
end-to-end regression. This path covers JSON-callable Python functions.
not arbitrary test suites or hostile code with access to the host Docker
daemon. Use an immutable image digest for reproducible production runs. The
ordinary verifier remains available for trusted projects; its false-acceptance
bug is still a product gate until the default runtime is redesigned after the
frozen study. The reproducible [boundary audit](docs/audits/2026-09-22-oracle-boundary.json)
records old false acceptance, new forged-candidate rejection, correct-candidate
acceptance and the Docker image ID; rerun with
`.venv/bin/python -m evals.oracle_boundary_probe`.
The [adapter-shadow audit](docs/audits/2026-09-23-adapter-shadow.json) proves
why the isolated adapter invocation in the spec matters; no provider call was made.
Keep the oracle's `--timeout` below the outer coding timeout so Docker cleanup
can run before the outer process limit; the defaults are 60 and 180 seconds.

Default database: `.stratum/state.sqlite`. Default budget unit: **UTF-8 bytes**,
not tokens. `--meter cl100k_base` uses the named tokenizer on the whole JSON
request Stratum owns. Provider message framing and tool definitions are additional.
The first tokenizer use may fetch its encoding data.

`index --include src --include docs` creates an immutable filtered scope. Refresh
retains its filter. Use a new scope name for different roots/filters. Inventory
respects ripgrep ignore rules, excludes common generated/dependency directories,
environment files, binaries and files over 2 MB. This is **not a secret scanner**:
inspect your scope before sending evidence to a remote model.

`ingest support ticket:123 /path/to/ticket.txt` registers a non-code snapshot.
It does not check whether the remote ticket has since changed.

### Optional local semantic search

```sh
.venv/bin/python -m pip install -e '.[semantic,tokens]'
# Explicit opt-in: downloads the embedding model, then encodes a small scope.
.venv/bin/stratum embed --scope project --max-chunks 5000
.venv/bin/stratum --semantic research 'Can I get money back after an accidental purchase?' --scope project
```

This uses FastEmbed 0.8.0 with `BAAI/bge-small-en-v1.5`, about 64 MiB of downloaded
artifacts here, and CPU inference. No remote embedding inference is used. Query
mode loads local artifacts only; preparation is the explicit download step.
Vectors are keyed by source version and a fingerprint of the model/tokenizer
artifacts. Repeated query vectors are cached. New/changed chunks fall back to
lexical search until `embed` is run again; missing coverage is reported.

This first backend uses an exact vector scan, limited to 20,000 scoped chunks,
and preparation is capped at 5,000 new chunks per invocation. Use filtered scopes.
Oversized chunks are skipped; the encoder itself has a finite input window.
Similarity scores are not calibrated correctness probabilities. Model startup,
artifact hashing and local inference are costs, not free work. A persistent
`--semantic serve` process amortizes startup; the native subprocess adapters
currently load the encoder per research invocation.

## Pi and Oh My Pi

First index a scope, then configure the extension's permitted database/scopes:

```sh
export STRATUM_DB=/absolute/path/to/stratum/.stratum/state.sqlite
export STRATUM_SCOPES=project
export STRATUM_METER=cl100k_base
export STRATUM_MAX_BUDGET=3000
pi -e /absolute/path/to/stratum/integrations/pi.ts
# or:
omp -e /absolute/path/to/stratum/integrations/omp.ts
# For source questions with a known indexed path, use early source prefetch:
omp -e /absolute/path/to/stratum/integrations/omp-prefetch.ts
```

The extension uses this checkout's `.venv/bin/python`; override using the absolute
`STRATUM_PYTHON` path if necessary. The model cannot change the database, allowed
scopes, interpreter or maximum tool budget. Nothing is added to global settings.
Set `STRATUM_SEMANTIC=1` to use a previously prepared embedding index.

Native loader/subprocess tests (no provider call):

```sh
cd integrations
npm ci --ignore-scripts --no-audit --no-fund
node smoke.mjs pi
bun smoke.mjs omp /absolute/path/to/installed/@oh-my-pi/pi-coding-agent
bun smoke.mjs omp /absolute/path/to/installed/@oh-my-pi/pi-coding-agent prefetch
```

Verified here with Pi **0.86.1** and installed OMP **18.2.9**. The corrected OMP
extension matches the native runtime's abort-signal argument order; the
[five-pair live OMP result](docs/OMP_PLUGIN_EVAL.md#compact-tool-paired-result)
records 28.4% fewer reported tokens on five authored source questions when
OMP's compact tool mounting is enabled; this is not a general cost guarantee.
On a separate frozen 16-question GLM-5.3-Flash source validation set, early
prefetch preserved 16/16 answers and reduced OMP-reported total tokens by 73.2%.
The [full token study](docs/TOKEN_REDUCTION_EVAL.md) also records coding and
context trials where gains were smaller or negative. Editing prefetch is off by
default because its coding trials did not establish a reliable token saving.
For supported JSON-callable Python coding, `stratum code` can use the optional
[restricted OMP SDK adapter](docs/CODING_HARNESS.md#commands-and-adapters) with
parent-owned Docker verification. Its twelve-task development comparison used
97.6% fewer reported model tokens at 12/12 hidden acceptance in both arms;
this is an authored small-task result, not a general workload guarantee.
The research checkout
of OMP is **18.2.7**; its source API was inspected, not its native loader executed.
MCP clients can start `.venv/bin/stratum --db /absolute/database.sqlite serve`.
That interface trusts the client to select scopes; use separate databases for
different authorization domains. It is not a multi-tenant service.

## Stateless sessions

A session is a bounded reasoning/research loop. Every call receives the immutable
objective, acceptance requirements, valid decisions and fresh selected evidence.
Full requests/responses remain in the local `session-audit` scope, not the next
prompt. Allowed model actions are research, remember, advance, answer and abstain. They
cannot execute shell commands. The operator-configured adapter is trusted code.

`advance` records 1–4 cited findings and changes research focus in one reply,
avoiding a separate memory-only model round. Each finding has a unique name
(at most 80 characters), value (1,000 characters) and exact evidence IDs. The
entire batch is validated before an atomic database commit. Fresh, scope-checked
decisions can supply citation IDs in later turns without replaying old raw tool
output. IDs must be copied exactly, without path/line annotations. Invalid or
stale citations fail closed; stored claims are not independently verified truth.

```json
{
  "action": "advance",
  "query": "Read beta.txt STATUS",
  "observations": [
    {"name": "alpha-status", "value": "AMBER", "citations": ["COPY_EXACT_RECEIVED_REF"]}
  ]
}
```

In the [scripted protocol ablation](evals/session-advance-v2.json), five linked-file
tasks use **22 adapter calls instead of 39** and **13,652 owned input units instead
of 22,435 (39.1% less)**. Both arms retain all required statuses and citations.
The one-step control gets no call saving and costs 69 extra input units because
the action schema is larger. Both arms use current citation/freshness checks;
this is an action-protocol ablation, not a frozen old-engine or native-harness
comparison. Scripted decisions do not establish live-model savings.

A [live cross-file smoke test](evals/session-live-state-v1.json) used `advance`,
returned both expected statuses, cited both sources and left source files
unchanged. It took three calls: the model re-read an unverified saved claim.
Thus the scripted two-call result does not yet transfer to this live case. The
first live run's citation-format failure and its usage receipts are retained too.
Reported usage now survives proposal-validation failures; missing usage stays
unknown.

Optional source excerpts are now implemented: set `"decision_evidence": true`
in a session spec. They are **off by default**. The compiler derives complete
contiguous source lines, up to 512 UTF-8 bytes per excerpt and eight references.
Combined excerpt context is capped at 1,000 meter units or one quarter of the
request budget, whichever is smaller, and must fit after current research.
Oversized single lines are omitted, not cut into misleading quotes. Structural
projections retain their locator and are never truncated. Quotes do not upgrade a
recorded claim to verified truth: a false claim can have a contradictory source.
All retained decision sources are rechecked at the compilation boundary, even
when quotes are disabled or cannot fit. These are byte-version checks, not
semantic entailment or external-world verification.

The [live control/quote pair](evals/session-witness-live-v1.json) both succeeded
in two calls. Quotes increased owned input from 1,027 to 1,116 units and reported
CLI input from 27,152 to 27,237 tokens. No saving was demonstrated, so automatic
inclusion was not adopted. This is one unpinned-model task pair, not a statistical
estimate. Excerpts can be useful for inspecting retained claims.

Retained values that match complete contiguous source lines now receive a
`current_source_excerpt` grade with their source location; exact complete JSON
projections receive `current_structured_projection`. Substrings, paraphrases and
inferences remain claims. This identifies source data, not truth or completeness.
The value itself carries the quote, so optional witnesses do not duplicate it.
Repeated references share one initial resolution within a compilation; final
freshness checks remain, and nothing is reused across compilation calls.

Two three-file live comparisons retained in [v1](evals/source-memory-live-v1.json)
and [v2](evals/source-memory-live-v2.json) passed in both arms, but **all four runs
needed three calls** and quote memory increased input in both comparisons. V2
shortened protocol wording and reversed arm order; it is a separate development
experiment, not an identical replication. Neither establishes efficiency gains.
The current [scripted protocol ablation](evals/session-advance-source-values-v1.json)
still passes all five chains (39 → 22 calls; 21,811 → 13,168 owned units).

The compiler also suppresses fully covered line ranges from overlapping index
chunks, even when their references differ. This is enabled by default; it removes
duplicate returned lines, not unseen evidence. Regression tests cover clipped
current evidence that shares a reference with distinct remembered lines.

Example spec (replace absolute paths and indexed scope):

```json
{
  "objective": "Explain how token validation works, citing source evidence.",
  "scopes": ["project"],
  "requirements": ["Report missing evidence instead of guessing."],
  "adapter": ["/absolute/stratum/.venv/bin/python", "-I", "-m", "stratum.model", "/absolute/stratum/examples/deepseek-model.json"],
  "max_calls": 4,
  "budget": 3000,
  "total_input_budget": 12000,
  "max_response_bytes": 16000,
  "timeout": 90,
  "deadline": 300
}
```

```sh
# Supply DEEPSEEK_API_KEY through your normal secret manager/environment.
# This command makes paid requests when the configured credential is present.
.venv/bin/stratum --meter cl100k_base session /path/to/spec.json --id research-001 --root /path/to/project
```

Endpoint, model and key environment variable are explicit model configuration.
The example's model name was checked against current DeepSeek documentation;
availability and prices can change. No credentials are read from another agent's
auth store. Missing credentials fail closed. Jev is researched but not called or
required; a remote classifier must earn its extra cost in a routing ablation.

The limits bound adapter invocations, owned input units and response bytes, **not
an exact dollar ceiling**. A custom adapter could internally make multiple calls.
The supplied HTTP adapter makes one attempt and sets a provider output-token cap.
Failed/timed-out requests may still be billed. Optional model `prices` requires
all three USD-per-million rates: `input_per_million`, `cached_input_per_million`,
`output_per_million`. Missing usage or rates remain unknown, never zero.

An answer ends as `answered_unverified`: valid citation IDs do not prove semantic
correctness. Use an independent verifier. Reopening a terminal session returns a
clearly labeled historical record, not a fresh verification. An interrupted
adapter call requires reconciliation; it is never blindly replayed.

## Workflow stages

`stratum workflow /path/to/spec.json --root /path/to/project --run unique-run-id`
executes a dependency-checked stage list. Actions are `research`, `command`,
`model`, `gate`, and `remember`. Commands are trusted explicit argument arrays.
The scheduler is currently **serial**; independent branches may continue after a
failure, but do not run concurrently. A workspace-wide POSIX lease prevents two
Stratum executions from racing in the same root.

For a command stage set `junit` to a new per-run report path inside the root. A
gate must depend explicitly on that command and name it as `receipt`. A report
that already exists is rejected. Zero tests, all-skipped tests, failures, process
errors and source changes fail the gate. This does not prove tests are adequate,
nor cover unindexed binaries/build inputs. No git writes, deployment or external
ticket mutations are performed by the runtime itself.

Experimental `--edit-format unified` (or `"edit_format": "unified"` in a coding
spec) permits multiple exact context hunks per file, using version-checked,
numbered evidence. It rejects unseen source ranges and never fuzzy-applies a
patch. Substring edits remain the default: offline dispersed edits shrink, but
short patches and protocol instructions grow. See the
[edit contract and comparison](docs/CODING_HARNESS.md#experimental-multi-hunk-edits).

## Evidence so far

The generated [local test report](evals/local-tests.json) records the suite count,
failures, skips and source hashes. Refresh it with
`.venv/bin/python integrations/check.py --output evals/local-tests.json`.
Native Pi/OMP
smoke checks pass, including pre-start and in-flight cancellation. These use
deterministic chat-model doubles/local HTTP. Live checks are reported separately.

### Frozen edit-format / failure-location experiment

[Runner](evals/factorial.py) · [task definitions](evals/factorial_cases.py) ·
[parent-owned grader](evals/factorial_grader.py) ·
[subscription delegate bridge](evals/delegate_adapter.ts).

```sh
# Prepare and verify fixtures without inference; requires Node with TS support.
.venv/bin/python -m evals.factorial --output .stratum/my-factorial --model gpt-6-sol
# Explicitly consume coding-plan usage; also requires Bun and the sibling delegate.
.venv/bin/python -m evals.factorial --output .stratum/my-factorial --model gpt-6-sol --execute
```

The bridge expects `../opencode/packages/codex-delegator` relative to `ds/`.
It checks for ChatGPT-plan authentication and refuses an API-key/exec fallback.
Do not change the frozen fixtures, runtime or transport between arms. Completed
results are reused, not charged again; interrupted runs require reconciliation.

The completed Sol study is in `.stratum/factorial-live-v3-sol/`; its
[48-row audit](docs/audits/2026-09-23-factorial-sol-final.json) includes all
attempts and token receipts. The earlier V2 study remains incomplete and separate;
V1 is also retained. Never pool models into one matched trial.

Count **all** attempts, reported input plus output, calls, correct outcomes and
whole-task time. A default candidate must lose no paired successes and improve
tokens per success by at least 10%, with complete usage and no contaminated runs.
The Sol study retains the `substring` default: no tested alternative meets the
gate. See [the task register](docs/TASKS.md).
Hidden fixture assertions are not an
independent benchmark or a secure sandbox; TypeScript execution is not type checking.

### Optional request-local identifier encoding

The standalone HTTP model configuration accepts `"compact_ids": true`; the
existing-login CLI adapter accepts `--compact-ids`. Both default to off. They
replace full evidence/version hashes with short request-local IDs in typed
metadata only. Source text, objective, requirements, saved claim text and edit
bodies are unchanged. Structured citations and edit versions are restored to
their full hashes before normal scope, freshness and exact-edit validation.
Unknown IDs, wrong-type IDs and double encoding fail closed. A request-derived
namespace helps catch accidental cross-request reuse; these IDs are not security
or authorization tokens. The mapping stays local to the adapter call.

Do not enable this for tasks that need to reason about literal digest values.
The decoder only handles structured citations and edit-version fields; it does
not rewrite IDs quoted inside free-form answer, query or observation text.
This does not change Pi/Oh My Pi host prompts or their tool-reference protocols.

On [five captured harness requests plus a no-ID control](evals/compact-ids-v2.json),
owned serialized input fell from **3,791 to 3,549 cl100k units (6.4%)**. All typed
round trips matched and source/claim text was unchanged. This is an offline
transport check, not billed-token or quality evidence. Added contract text can
increase UTF-8 byte size even when tokenizer units decrease. Usage receipts
record original/sent byte sizes and the sent-request hash separately; compiler
input budgets still count the original pre-adapter request.

The [live integration checks](evals/compact-live-v1.json) retain both outcomes:
one coding edit passed three visible tests in one call with the original source
untouched; the research task exhausted its three-call budget rechecking claims.
There was no matched live control, and the CLI model was not pinned. The option
is experimental, not evidence of improved end-to-end efficiency.

### Bounded-memory search and native Pi overhead

Semantic search now streams vectors in batches of 128, retains a bounded
top-results heap and fetches full text only for the winning dense candidates.
On the [8,000-vector algorithm ablation](evals/semantic-memory-v1.json), median
fresh-process peak RSS fell **63.2%**, from 111.8 MB to 41.1 MB. Returned IDs and
scores matched in all six trials. This compares our previous search algorithm,
not another harness, and excludes real embedding-model initialization.
The [real local-model regression](evals/synthetic-v4-streaming.json) still finds
24/24 annotated facts; the [source retrieval checks](evals/retrieval-streaming-v1.json)
retain 12/12 required passages. Neither is a live answer-quality benchmark.

We also ran the actual Pi 0.86.1 SDK, built-in read tool and provider serializer
against a loopback scripted model. Twelve independent lookups all returned the
expected answer in every arm:

This captured run predates the `advance` action schema; it is historical evidence,
not a measurement of the latest session protocol's input size.

| Configuration | HTTP calls | Input wire JSON, cl100k units | Sampled client process-tree peak | Elapsed |
|---|---:|---:|---:|---:|
| Pi full-file reads, persistent session | 24 | 421,932 | 161.7 MB | 0.643 s |
| Pi one-line reads, persistent session | 24 | 36,444 | 157.9 MB | 0.506 s |
| Pi one-line reads, fresh session per question | 24 | 19,020 | 154.5 MB | 0.469 s |
| Stratum, fresh compiled objective | 12 | 12,316 | 65.3 MB | 1.501 s |

Against the strongest input baseline, this is **35.2% less serialized input** and
**57.7% less sampled process-tree RSS**, but **higher local latency**. Fresh Pi
sessions reuse the loaded runtime. These are one-run measurements, not controlled
latency estimates. RSS sampling can miss brief peaks. Native runtime choice and
configuration contribute to memory differences; this does not isolate context
compilation's effect. Wire JSON units include request framing and are **not billed
tokens**. Independent lookup tasks do not test cross-question memory, coding
ability, model reasoning or production defaults. No remote model was called.

The [complete development series](evals/native-context-v1.json) retains all seven
runs, including an initial two-question loss and a discarded additive filename
ranking regression. Filename priority now multiplies relevance, preserving the
distinction between useful and background chunks. Exact path and comparison
cases have regression tests.

Reproduce without provider credentials:

```sh
.venv/bin/python evals/semantic_memory.py --output .stratum/my-memory-report.json
.venv/bin/python evals/native_context.py --turns 12 --output .stratum/my-native-trace
```

The native trace requires the Pi SDK installed under `integrations/node_modules`.
Use a new output directory; previous native trace artifacts are not overwritten.

### Live coding comparison

Three newly authored Python repair tasks, each with additional acceptance checks
withheld from model context, ran through the same edit/verifier protocol. Both
arms used `gpt-6-astra`, medium reasoning, Codex CLI 0.155.1, three-call limits and
identical source snapshots. The baseline sends the full workspace plus prior
turns; Stratum sends freshly compiled evidence. All six runs needed one call.

| Aggregate over 3 tasks | Full-workspace baseline | Stratum compiled |
|---|---:|---:|
| Visible + withheld checks passed | 3/3 | 3/3 |
| Owned input, cl100k_base units | 20,762 | 2,753 |
| CLI-reported input tokens, including CLI overhead | 59,900 | 41,880 |
| Cached input tokens | 27,264 | 31,360 |
| Output tokens | 791 | 933 |
| Adapter latency total | 42.82 s | 44.25 s |

**30.1% fewer reported input tokens**, but slightly more output and latency in
this run. Cache state was not controlled; do not interpret the uncached-token
split as an intrinsic caching improvement or turn tokens into a dollar claim.
This is a small synthetic development comparison, not a native Pi/OMP benchmark,
independent real-world validation, or a live long-history/multi-turn test.

The [first run](evals/coding-live-v1.json) and [post-review run](evals/coding-live-v2.json)
are both retained, including frozen protocols, task definitions, source hashes,
per-task outcomes and raw usage receipts. The final verification-race hardening
was tested after the second comparison; see the coding guide. Reproduce with
`.venv/bin/python evals/coding_live.py --output .stratum/my-live-eval --execute`.
Omitting `--execute` only freezes the protocol and makes no model call.

The 12 known-symbol development queries span eight source checkouts:

| Selector | Correct file | Required passage | Median reduction vs oracle full file |
|---|---:|---:|---:|
| First baseline | 12/12 | 7/12 | 50.9% |
| Revised selection | 12/12 | 9/12 | 58.0% |
| Identifier/declaration hints, current | 12/12 | 12/12 | 58.0% |

See [baseline report](evals/baseline-v1.json) and
[revised report](evals/retrieval-v2.json). The revised selector was developed after
examining baseline failures: these are **development results, not held-out
validation**. One annotated passage does not establish full evidence recall.
The full-file comparator knows the correct file and is not a simulated Pi/OMP
trajectory. One revised case still expands context versus that comparator.
No task success rate, live provider cost or universal savings claim follows from
these retrieval-only results.
The [earlier report](evals/retrieval-current.json) includes implementation hashes
and measured source bytes read, including freshness checks.

New synthetic checks exposed failures hidden by known-symbol queries:

| Synthetic retrieval family | Lexical v1 | + JSON field extraction | + actual local embeddings |
|---|---:|---:|---:|
| Exact code symbols | 6/6 | 6/6 | 6/6 |
| Corrected document snapshots | 6/6 | 6/6 | 6/6 |
| Small fact inside oversized JSON | 0/6 | 6/6 | 6/6 |
| Support-policy paraphrases | 0/6 | 0/6 | 6/6 |

Reports: [first stress run](evals/synthetic-v1.json),
[structured extraction](evals/synthetic-v2-structural.json),
[hybrid retrieval](evals/synthetic-v3-hybrid.json). These are small, newly authored
synthetic regression cases, not independent held-out real-world validation.
The paraphrase cases have very small corpora. Retrieved fact presence is not
answer correctness, complete recall or prompt-injection resistance. The hybrid
run used a real local embedding model, but no generative model answered the tasks.

Rerun with `.venv/bin/python evals/run.py --output evals/local-run.json`.
Cold indexing and refresh costs are distinct from warm query latency. The
first indexer needlessly scanned the search table when inserting unseen files;
that path was removed. The repaired DSH cold index took about 10 seconds here;
this single-machine observation is not a portable performance guarantee.

## Next gates

### Recent runtime improvements

The coding loop now follows static Python imports locally (`--dependency-depth`
0/1/2, default 1), extracts bounded JUnit failure details, rejects no-op/cyclic
edits, normalizes repeated research queries and supports `--total-input-budget`
and `--max-response-bytes`. `stratum report RUN` summarizes historical outcomes
and usage while preserving unknown values. None of these caps is a dollar cap.

A [local feature ablation](evals/local-planning-v1.json), with no chat-model calls,
found required dependency definitions in 0/12 cases without import following,
8/12 with one hop and 12/12 with two. Total owned input increased from 2,902 to
5,181 tokenizer units as the missing evidence was added; all requests stayed
within budget. This measures synthetic evidence coverage, not model success.

On 12 noisy failure fixtures, the old 2,000-character log tail retained no target
failure details; structured JUnit extraction retained all 12, using 2,198 bytes
versus 24,000 bytes across the tails (90.8% lower). This is a local diagnostic
comparison, not 90.8% end-to-end token or cost savings. Reproduce with
`.venv/bin/python evals/planning.py --output evals/my-planning-run.json`.

### Remaining outcome gates

An experimental [test impact planner](stratum/impact/plan.py)
applies Umwelt Impact's full-suite rule to Stratum's local `unittest` suite. From
this checkout, run
`.venv/bin/python -m stratum.impact.plan --changed stratum/coding.py`.
It orders changed test files, then tests with a direct static import, and labels other tests
`unknown`, and retains every discovered test. It does not execute or skip tests,
use coverage, or change the frozen coding study. The full suite remains the
verification oracle. `unittest` discovery imports test modules, so run the
planner only on a trusted checkout; it is not an execution sandbox. The
[CI workflow](.github/workflows/verify.yml) now runs
that suite on Linux/macOS and Python 3.11/3.12/3.14; hosted results are still
needed before claiming cross-platform support.

For a measurable shadow run, save the plan with
`.venv/bin/python -m stratum.impact.plan --changed stratum/coding.py --output impact-plan.json`,
then run
`.venv/bin/python -m stratum.impact.verify --plan impact-plan.json --output impact-receipt.json`.
The second command runs prioritized tests first in a bounded byte copy of the
repository and then the complete suite in its normal discovery order on the
original checkout. Its receipt records
timing, failures and source checks; an existing receipt is never replaced.
Tests and discovery code still run without OS containment, so use a trusted
checkout. External services, shared temporary paths and host processes can
still carry effects between phases; the copy is not an OS isolation proof.
This path has no provider calls and does not measure saved tokens.

Immediate order: finish the frozen four-arm measurement; diagnose its actual
edit/repair failures in a separate version; expand to independent tasks and a
native targeted-read comparator; then improve language coverage, phase progress
and execution/recovery boundaries as the evidence warrants. The
[architecture task list](docs/ARCHITECTURE.md#upcoming-tasks-in-order) states the
current sequence; the [roadmap](docs/ROADMAP.md) retains the wider acceptance gates.
No routing, vector index, extra host or compaction factor is being added to the
current study.

Request-local compact IDs currently have working-tree implementation, but this
documentation does not establish their correctness or savings. They remain an
opt-in experiment pending the roadmap's round-trip, stale-response and live-task
gates. Optional decision excerpts also remain off by default after a live pair
showed added input without fewer calls. Neither feature is a completed efficiency
claim merely because code exists.

The target remains better cost per correctly completed task. Neither an 80%
universal reduction nor superiority over all harnesses has been established.

Run `stratum-doctor` after installation to test Python, SQLite FTS5 and `rg`.
Use `stratum-doctor --json --require-tokens --require-bun` when using tokenizer
budgets and the subscription delegate; add `--require-docker` when using the
isolated Python oracle. This checks local prerequisites only; it does not test
model access or certify containment.

Earlier live coding used the installed CLI's supported existing login; the
current four-arm study uses the sibling delegate's app-server path and existing
subscription. No credential files or key values were needed. DeepSeek, GLM and
optional remote routing have not been exercised in this study.

[Architecture](docs/ARCHITECTURE.md) · [Roadmap](docs/ROADMAP.md) ·
[Research and prior art](docs/RESEARCH.md)
