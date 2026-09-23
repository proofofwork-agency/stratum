# Stratum coding harness

Stratum is a standalone, provider-independent harness. Pi and Oh My Pi integrations
are complementary retrieval plugins, not its underlying runtime. DeepSeek Harness
was studied as prior art; DeepSeek is an optional model provider.

The central design: **recompile the needed working state, do not replay the
investigation transcript.** Local software searches and reads the filesystem,
validates source versions, executes trusted checks, and records results. The
model proposes edits or asks one focused research question.

## Execution contract

1. Validate exact writable paths, limits and operator-supplied verifier argv.
2. Copy a bounded, link-free workspace to a separate candidate. Preserve original
   writable bytes and permissions. Environment/generated trees are excluded.
3. Execute acceptance checks once. A passing baseline needs no model request.
   Missing, empty, all-skipped, malformed or timed-out checks cannot pass.
   If a one-file objective contains a complete set of uniquely matching fenced
   old/new replacements and no separate requirements, Stratum can compile it
   locally. It still checks the candidate with the same parent-owned verifier;
   a failed check restores the source and continues through the ordinary agent.
4. Compile the immutable objective, requirements, current source versions,
   selected evidence and bounded structured JUnit failures into one request.
   Scoped static Python import hints can add definition-bearing dependency chunks
   without an extra model turn; unresolved/ambiguous imports remain explicit.
   Experimental `"failure_context": true` also prioritizes up to eight source
   locations parsed from failed JUnit entries. It is off by default. Locations
   must resolve to the same tested digest within the indexed candidate scope;
   log paths cannot read outside it. Existing budgets and final freshness checks
   still apply. A traceback location is a retrieval hint, not proof of the cause.
5. Accept `edit`, `research` or `abstain`. Edits require approved paths and SHA256
   preconditions. Default edits use one uniquely matching substring; experimental
   unified edits use exact, visible line ranges (below). New files require null
   version. No model-generated commands, file deletion or git.
6. Edit only the candidate, refresh evidence and rerun checks. Content and modes
   must match before/after execution. Non-writable files remain frozen.
7. Stop at a passing candidate, abstention, invalid action, repeated research,
   timeout, total input cap or round cap. Research requests consume those caps too.
   No-op edits and revisited source versions stop before re-executing tests.

The verified version is the exact post-check snapshot that matched the pre-check
snapshot, not a later rescan. Subsequent changes invalidate application. Tests
establish only what they cover. Full requests, responses, logs and patches stay
local. Later prompts retain the objective and necessary evidence, not raw history.

## Commands and adapters

`stratum fix` is the Python-function convenience entry point. `stratum code SPEC.json`
accepts the model adapter or restricted agent and coding settings. It requires
either an external Python `--catalog` or a language-neutral `--plan`; both
construct a parent-owned Docker verifier. See
[the no-provider demo](../examples/coding-demo.json).
Replace its deterministic adapter with a real inference transport:

```json
["/absolute/stratum/.venv/bin/python", "-I", "-m", "stratum.codex_adapter", "--model", "gpt-6-sol"]
```

or:

```json
["/absolute/stratum/.venv/bin/python", "-I", "-m", "stratum.model", "/absolute/model.json"]
```

For OMP's configured GLM model, the bounded direct-patch adapter is:

```json
["/absolute/stratum/.venv/bin/python", "-I", "-m", "stratum.omp_adapter", "--model", "zai/glm-5.3-flash", "--review"]
```

This optional adapter needs Bun and an installed OMP package. It uses an OMP
SDK session with a small, explicit system prompt, `restrictToolNames: true`
and MCP disabled. The usual OMP CLI `--no-tools` only disables built-in tools;
an earlier CLI pilot unexpectedly reached a configured MCP tool once. The SDK
adapter rejects any tool event and accepts only the exact configured model.
The wheel includes its SDK transport script. `STRATUM_OMP_PACKAGE` may name an
absolute OMP package directory when `omp` is not on `PATH`.

For OMP coding with local source tools, omit `adapter` and set `agent_model`
in the `stratum code` spec:

```json
{
  "objective": "Fix add in arithmetic.py to return the sum of its arguments",
  "writable": ["arithmetic.py"],
  "agent_model": "zai/glm-5.3-flash",
  "max_model_tokens": 20000,
  "max_rounds": 2,
  "timeout": 150
}
```

Run `stratum code SPEC.json --root PROJECT --run RUN_ID --catalog CATALOG.json`
and inspect the returned patch before `stratum apply-candidate RUN_ID`. The
agent runs in the isolated candidate with five core SDK tools:
`source_read`, `source_search`, `source_excerpt` and SHA-256 guarded
`source_edit`/`source_edit_batch`. The batch tool applies 1–20 exact
replacements atomically, with a required occurrence count for each one.
When the objective describes an adjacent duplicated block, a sixth guarded
tool, `source_remove_duplicate`, can remove the second exact copy locally. It
refuses ambiguous start lines, unequal copies and stale file hashes. For this
operation, the agent receives only parent-calculated candidate file hashes at
the start and can call the tool without fetching source text. Other objectives
retain the five-tool surface. For one writable file of at most 8 KB with
explicit fenced old/new snippets, the agent can likewise receive only its
current hash and attempt an exact guarded edit directly. Escaped Unicode
literals and structural moves or wraps use the ordinary source-reading path.
Files over 8 KB use search or bounded line excerpts so a small
edit does not push the whole file through model context. For excerpts below
line 80, the agent may also receive up to four relevant import lines from that
file's header, bounded to 1,500 bytes, so it can reuse local helpers without a
whole-file read. It cannot
invoke OMP's built-in shell, file tools, extensions or MCP. Each writable path
is exact; protected files and source permissions are checked after the agent
returns. Every provider turn, tool event and usage count is retained. The
parent-owned Docker oracle decides whether the candidate passes, and the
original stays untouched until explicit promotion. Agent mode requires an
installed OMP package, Bun and model access through that package. It has no
model-generated shell command. `require_edit` defaults to true in this CLI
mode so an incomplete baseline smoke test does not skip the objective.

For other languages, give `stratum code` an operator-owned `--plan PLAN.json`
outside the project. A plan pins a locally available Docker image and 2–20
cases. Each case has a name, command argv, stdin, exact expected stdout and
expected exit code. For example, a Bun-enabled image can check TypeScript:

```json
{
  "image": "stratum-test-linux:py312-bun",
  "cases": [
    {"name":"positive","argv":["bun","-e","import {sum} from './main.ts'; console.log(sum(3,2));"],"stdin":"","expected_stdout":"5\n","expected_exit":0},
    {"name":"mixed","argv":["bun","-e","import {sum} from './main.ts'; console.log(sum(-1,1));"],"stdin":"","expected_stdout":"0\n","expected_exit":0}
  ]
}
```

The image must already exist and include Python to run the parent-supplied
case driver; it is never pulled during verification. The plan and expected
outputs are not mounted into the container or sent to the model. Candidate
source is mounted read-only; the container has no network, Docker socket or
host credentials. The parent creates the JUnit report from bounded process
results. `--image` applies only to `--catalog`; a plan owns its image. This
supports multi-language checks, but the operator must supply cases that
actually cover the objective. The lower-level `CodingRun` API with arbitrary
verifier argv does not inherit this Docker boundary.

Put this array in the `adapter` field of a `stratum code` spec. Use a
`budget` large enough for the complete current writable files, for example
5,000 UTF-8 bytes on small modules, and set `max_rounds` to two or more if the
Docker acceptance checks can guide a repair. Set `"require_edit": true` when
the objective requires a code change even if the supplied smoke tests pass.
This prevents an incomplete smoke suite from ending the run before the model
addresses the objective. The new candidate must still pass the parent-owned
verifier. The adapter reconstructs each
file only when the supplied evidence hashes to its current source version; if
evidence is partial, it requests more research. It asks OMP for full replacement
bytes in a tool-free turn, optionally asks a second model turn to check edge
cases, then returns SHA-256 guarded edits. OMP never receives a writable
candidate directory. Raw OMP events are saved in CodingRun's private audit
directory even when parsing fails, so every attempted provider turn can be
counted. The parent-owned Docker oracle still decides whether the candidate
passes; promotion remains a separate explicit action.

In guarded agent mode, a failed parent check is returned to the next attempt
as bounded JUnit case details. Docker command cases include a short preview of
observed process output, labeled as untrusted test data. Expected outputs
stay in the parent-owned plan. Compiled Go tests need temporary space to build
and run the test binary; the command case container now provides a 256 MB
executable temporary mount while keeping candidate source read-only, network
disabled, and the 512 MB memory cap.

The earlier CLI transport passed 6/6 hidden checks on one authored Python
development set versus 5/6 for an OMP read/edit agent, using 102,092 versus
240,389 reported tokens. On twelve distinct authored tasks, the restricted SDK
transport passed 12/12 in both arms and used 10,595 versus 442,780 reported
tokens. These tasks and earlier failures influenced the adapter design, and the
Stratum side received local smoke-test feedback. See
[the full study](TOKEN_REDUCTION_EVAL.md). This is a promising supported-scope
result, not an independently sampled global guarantee.

Adapters read one JSON request from stdin and return one JSON object. They are
trusted operator-supplied programs, not scripts generated by the model.
Keep the `-I` flag for Python module adapters. The earlier
[adapter-shadow audit](audits/2026-09-23-adapter-shadow.json) demonstrates the
previous candidate-cwd vulnerability without a provider call. The current
runtime starts adapters outside candidate module resolution, and the supported
`fix` command supplies an isolated adapter by default.

The Codex transport starts an ephemeral CLI execution in an empty temporary
directory with read-only mode, ignored user config and web search disabled.
Unknown event schemas or tool actions invalidate the result. Authentication
remains owned by the CLI; no credential files are read. This transport has
considerable CLI instruction overhead; it is **not a minimal raw API call**.
Internal provider requests/retries and dollar billing are unknown. OpenAI Docs
guided the supported existing-login/JSONL integration:
[official non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode).

The CLI verifier argv runs with candidate cwd and a minimal environment without
inherited model credentials. `{report}` becomes a fresh JUnit path written by
the parent-owned Docker oracle; candidate code runs only in the read-only
container. The lower-level Python `CodingRun` API still accepts arbitrary
operator verifier argv for experiments and does not provide that safety boundary.

## Experimental multi-hunk edits

Set `"edit_format": "unified"` in a coding spec, or pass `--edit-format unified`
to `stratum fix`. The default remains `substring`; formats are
not silently mixed. The model receives numbered evidence, original line ranges,
source versions and line-ending information, all counted in the request budget.
Numbers are display labels, not source content. Example reply:

```json
{
  "action": "edit",
  "edits": [{
    "path": "arithmetic.py",
    "version": "COPY_THE_CURRENT_SOURCE_VERSION",
    "diff": "@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"
  }]
}
```

Use only `@@` hunks, without `---`/`+++` filenames, rename directives or binary
patches. Each file may contain up to 64 ordered, nonoverlapping hunks; there is
still at most one edit record per path and 20 paths per proposal. Old coordinates
refer to the original file; new coordinates must account for preceding changes.
Every context/removal line must match exactly. No searching for a nearby match,
offset adjustment or whitespace repair occurs. All files validate before any
candidate write begins, but installation is not a multi-file transaction.

Old hunk ranges must be covered by current-request evidence of the same path and
version. A zero-context insertion into an existing file requires visible adjacent
boundary lines. Missing evidence requires a research round; source knowledge from
some older call is insufficient. Creation uses `version: null` and `-0,0`.
Deleting all content leaves an empty file; deletion and rename are not supported.
Preserve LF/CRLF exactly, and use `\ No newline at end of file` markers for an
unterminated final line. Other source line separators are rejected in this mode.

The [offline protocol ablation](../evals/edit-protocol-v1.json) produced the exact
expected bytes for nine authored fixtures in both formats. Dispersed edits can
avoid returning the large unchanged region between them, but short edits cost
more: the small control grew from 63 to 92 response units. Summed response units
were 3,033 → 921, while instructions grew from 130 to 188 units **per call**.
This excludes numbered evidence, provider framing and live generation/repair
accuracy. It is not a measured whole-task saving; the mode remains opt-in.

## Application and recovery

`stratum status RUN` displays historical receipts without executing anything.
`stratum report RUN` shows input units, reported tokens, known usage subtotals,
missing usage and verification counts. Neither command revalidates the outcome.
`stratum apply-candidate RUN` checks that the original still matches its initial
content/modes and the candidate matches its tested version. Candidate bytes are
also revalidated while preparing writes.

Application preserves displaced originals in per-file, same-filesystem recovery
directories under `.stratum/promotions/`. It installs with exclusive hard-link
creation rather than overwriting a concurrently created destination. Conflicting
content is retained and reported. The ledger records recovery paths first.

This is **not a multi-file atomic transaction**. A brief missing-path window can
occur between moving an original and installing the candidate. Failure may leave
partial application. Avoid other workspace writers. The root lease serializes
cooperating Stratum processes, not arbitrary editors.

Interrupted `copying`, `calling`, `applying`, `verifying` or `promoting` operations
are not automatically replayed. Inspect `status`, candidate files and logs before
starting a new run ID. For partial application, compare current files with the
run's `originals/` and the recorded `displaced`/`proposed` recovery files. Preserve
concurrent human changes. Automatic merge/rollback and assisted reconciliation
are not implemented. Do not clear markers simply to force a retry.

## Trust and limits

- The copy is **not an OS security sandbox**. Verifiers execute project code on
  the host. Use an external container/sandbox for untrusted code. Environment
  filtering and snapshots do not prevent hostile host access, fabricated test
  output or external effects.
- Frozen means observed identical before/after execution, not filesystem-level
  immutability. Arbitrary outside mutation during a command is unsupported.
- The writable whitelist must exclude trusted acceptance code. Passing JUnit
  output does not prove test adequacy. Scope exclusions are not secret scanning.
- Copy limits: 20 MB/file, 200 MB total, 10,000 files; symlinks/special files
  rejected. Edited files must be UTF-8 and <=2 MB after replacement.
- Defaults: 3 rounds, 12,000 owned UTF-8 bytes/request, 180-second stage timeout
  (`fix`: 200), 900-second deadline. Named tokenizers exclude provider framing.
  These limits are not enforceable dollar caps.
- `total_input_budget` defaults to per-call budget times maximum rounds. Set it
  explicitly for a tighter aggregate cap. `max_response_bytes` defaults to 64,000.
  `dependency_depth` is 0/1/2, default 1, with up to 16 writable Python seed paths.
  Static import planning inspects at most 32 seed/transitive sources; it does not
  resolve dynamic imports, arbitrary sys.path customization or other languages.
- Serial workflow scheduling, no garbage collection, incomplete cross-language
  semantic retrieval and manual reconciliation remain material limitations.

## Verification and measurement

The [generated Python suite report](../evals/local-tests.json) records current
counts and source hashes. Coverage includes real subprocess edit/test/repair,
research-then-edit, protected acceptance files, missing/zero-test rejection,
stale versions, original preservation, application, permission-only changes,
concurrent-writer preservation, candidate-read races, exact tested-snapshot
capture, CLI events and no raw transcript replay. Native Pi/OMP smoke tests pass.
Additional tests cover static import scope/freshness/ambiguity, noisy failure
extraction, cumulative caps, cyclic edits and unknown-usage accounting.

The sibling OpenCode project's `codex-delegator` provided two bounded read-only
reviews. Findings led to permission tracking, canonical paths, consistent
exclusions, stricter CLI events, conflict-preserving application and exact
verification-snapshot capture. Failure state is persisted before optional patch
generation; rejected symlinks are not followed when rendering patches. Regression
tests exercise these fixes. This is review evidence, not security certification.

Both live comparison reports are retained: [v1](../evals/coding-live-v1.json) and
[v2](../evals/coding-live-v2.json). V2 has three synthetic repair tasks, each with
visible checks plus additional assertions withheld from model context. Both arms
passed 3/3. CLI input fell from 59,900 to 41,880 tokens (30.1%); owned request units
fell from 20,762 to 2,753. Output rose from 791 to 933 and total adapter latency
from 42.82 to 44.25 seconds. Cached input is reported separately, not free.

All tasks took one model call: live long-history savings remain untested. The
baseline sends a full workspace, including irrelevant archives; it is not an
optimized native Pi/OMP baseline. These are project-authored tasks, not independent
real-world grading. Cache conditions were uncontrolled. Protocol, model/CLI
versions, source hashes and every outcome are retained. No dollar or universal
quality conclusion follows.

Exact-snapshot and promotion-byte race fixes landed after V2. Their adversarial
regression tests pass. A separate live `stratum fix` smoke run passed all three
demo checks on the final coding path without changing the original. V2's frozen
implementation is preserved locally beside its protocol; its numbers are not
mislabeled as a fresh benchmark of later code.
