# Stratum — less repeated context, more verified work

> **Historical document.** This describes the earlier v1 Python harness (0.1.0), not the current product. The current product is the OMP context extension: see the [README](README.md) and the [technical overview](TECHNICAL_OVERVIEW.md).

## The 30-second explanation

Stratum is a working experimental coding harness: software that connects a
language model to source files, editing tools, tests and a durable task record.

Its premise is simple: **the model should spend its effort on reasoning, while
local software handles search, state management, repetitive checks and accounting.**

Instead of replaying a growing conversation, Stratum builds a fresh, bounded
brief for each model call. The brief preserves the goal, constraints and relevant
current evidence. Proposed changes are tested in a separate working copy before
an operator explicitly applies them.

We built the harness, native Pi/Oh My Pi retrieval plugins, reproducible checks
and a small live-model comparison. We have **not** established superiority over
other harnesses, an 80% end-to-end saving, or production-grade isolation.

For setup, see the [technical overview](TECHNICAL_OVERVIEW.md#the-python-package-v1). For execution and recovery
details, see the [coding guide](docs/CODING_HARNESS.md).

## 1. The business problem

A model request can contain much more than the information needed for its next
decision: old searches, repeated files, lengthy logs, instructions and abandoned
attempts. Shrinking this material is useful only if the model can still finish
the task correctly.

| Source of waste | What it means in practice | Stratum's response |
|---|---|---|
| Repeated investigation | More model turns coordinating file discovery | Local indexing, search and bounded Python import following |
| Growing conversation history | Old work keeps entering later requests | Fresh request compilation from durable state |
| Noisy test output | Useful failure evidence gets buried | Structured, byte-bounded JUnit failure extraction |
| Repeated unsuccessful edits | Calls and tests repeat an already tried state | No-op, edit-cycle and repeated-query detection |
| Forgotten constraints | A smaller prompt loses the original task | Mandatory objective and requirements in every request |
| Unclear savings | A smaller excerpt is mistaken for a smaller bill | Separate owned context, reported usage, cache and unknown billing |

These mechanisms target observable inefficiencies. We do not assume every other
harness is naive: the reference projects already implement substantial caching,
compaction, summaries and tool optimizations. [Research notes](docs/RESEARCH.md)
record what we actually inspected.

## 2. The product, in one picture

```mermaid
flowchart TD
    A[Goal and acceptance requirements] --> B[Local context compiler]
    C[Files and versioned evidence] --> B
    D[Durable task state] --> B
    B --> E[Bounded model request]
    E --> F[Model proposes edit or research]
    F --> G[Local validation and execution]
    G --> H[Tests in candidate copy]
    H --> I{Checks passed?}
    I -->|No, budget remains| D
    I -->|Yes| J[Verified candidate and receipts]
    J --> K[Explicit review and application]
```

The model is not the database, scheduler or test runner. Those responsibilities
belong to ordinary software. The model receives enough evidence to reason about
the current task, not a claim that it somehow remembers an omitted file.

### Three ways to use it

1. **Standalone harness:** own the complete context/edit/test/repair loop.
2. **Pi or Oh My Pi plugin:** add bounded research and evidence expansion to an
   existing setup. These plugins do not replace the host's history management.
3. **MCP retrieval service:** expose research and expansion to compatible clients.

Stratum is independently implemented, not a Pi or DeepSeek Harness fork.
DeepSeek is an optional model provider, not its architecture. Its model adapter
contract accepts other trusted implementations too.

## 3. What we built and how

### Step A: study existing work

We examined Pi, Oh My Pi and DeepSeek Harness, plus the supplied Reporecall,
Umwelt, ContextRelay, ThinkTank and batch-workflow projects. We reviewed research
on context selection, memory and long-context behavior. We treated prior results
as evidence to inspect, not proof that an entire approach already worked.

Useful ideas became implementation requirements: scoped evidence, immutable
content versions, fresh reads, frozen acceptance inputs, executable verification,
bounded repairs and explicit handling of interrupted effects.

### Step B: separate storage from model context

SQLite holds source versions, chunks, decisions, workflow state and receipts.
Lexical retrieval works locally; optional local embeddings improve some paraphrase
cases. Large JSON documents can be queried through field-level projections.

The compiler selects evidence within an explicit byte or named-tokenizer budget.
Source hashes let it reject stale references. Required task instructions cannot
silently disappear to make a request smaller.

### Step C: make edits testable and reversible to inspect

The coding loop copies an approved workspace, restricts editing to exact paths,
checks edit preconditions and runs an operator-configured verifier. Original
files remain untouched until explicit application. Displaced originals are
preserved if application encounters a conflict.

This is not a promise of atomic multi-file rollback or an OS sandbox. Those
boundaries matter and are described below.

### Step D: measure outcomes, not just prompt size

We added deterministic regression tests, native extension smoke tests, bounded
read-only reviews through the sibling Codex delegator, and live model experiments.
Reviews exposed concurrency and verification-snapshot bugs; fixes have regression
tests. All experiment versions are retained rather than selecting only winners.

## 4. What the numbers actually show

The existing live V2 comparison used three small Python repair tasks and additional
checks withheld from model context. Both arms used the same model and execution
protocol. The baseline sent the full workspace; Stratum selected evidence.

| Measure, total over 3 tasks | Full-workspace baseline | Stratum | Difference |
|---|---:|---:|---:|
| Tasks passing visible and withheld checks | 3/3 | 3/3 | Equal observed outcome |
| Owned request size, cl100k_base units | 20,762 | 2,753 | 86.7% lower |
| Reported input tokens, including CLI overhead | 59,900 | 41,880 | 30.1% lower |
| Reported input + output tokens | 60,691 | 42,813 | 29.5% lower |
| Output tokens | 791 | 933 | Higher |
| Total adapter latency | 42.82 seconds | 44.25 seconds | Slightly slower |

Source: [full V2 results and frozen protocol](evals/coding-live-v2.json).
[V1](evals/coding-live-v1.json) is retained too.

**Interpretation:** context selection worked on these examples without an
observed correctness loss. It did not prove an 80% bill reduction, lower latency,
general quality parity or superiority to an optimized native harness.

The sample is tiny and project-authored. All tasks completed in one model turn;
live long-history savings remain untested. Cache conditions were not controlled.
The comparison used a full-workspace baseline, not an actual Pi/OMP trajectory.
The results predate the newest dependency/failure-handling improvements.

### Why 86.7% does not mean 86.7% off the bill

```mermaid
flowchart LR
    A[Evidence and task brief] --> D[Whole model request]
    B[Transport instructions and framing] --> D
    C[Other model-visible overhead] --> D
    D --> E[Reported input tokens]
    E --> G[Usage accounting]
    F[Generated output tokens] --> G
    H[Cache treatment and provider prices] --> G
```

Stratum controls its brief. The login-based CLI test transport adds its own
instruction overhead. Output length and caching also affect usage. A direct HTTP
adapter is implemented, but matched live tests through it require a configured
provider credential; we have not measured that comparison yet.

Our success metric is **total cost per correctly completed task**, including
failed attempts, retrieval, verification and human rework—not tokens saved by
discarding necessary evidence. Dollar billing and human rework remain unmeasured.

## 5. The newest implementation improvements

| Improvement | Technical behavior | Intended business benefit |
|---|---|---|
| Import-aware local research | Follow scoped static Python imports, up to two hops; retrieve definition-bearing chunks | Fewer requests to discover adjacent implementation details |
| Failure-focused context | Extract failing test names/messages from JUnit under a byte cap | Preserve the useful failure while excluding repetitive logs |
| Cumulative input limits | Bound the sum of owned input across rounds, not just one request | More predictable run consumption |
| Response-size limits | Reject oversized adapter responses before processing proposals | Bound response handling and accidental transcript growth |
| Stop repeated work | Detect no-op edits, revisited source states and equivalent repeated queries | Avoid spending the remaining round budget on known repetition |
| Outcome/usage report | Separate complete totals, known subtotals and unknown attempts | Make tradeoffs visible without reporting missing usage as free |
| Bounded-memory semantic search | Score 128 vectors at a time; retain only top candidates before fetching text | Reduce retrieval RAM without materializing the complete corpus |
| Explicit filename priority | Prefer named paths while preserving within-file relevance and dependency planning | Avoid paying for unrelated documents that share common words |
| Save-and-continue action | Atomically retain up to four cited findings and request the next evidence in one reply | Remove memory-only model rounds on multi-step investigations |
| Failed-reply accounting | Retain reported usage even when citation or action validation rejects a reply | Count unsuccessful inference rather than hiding its consumption |
| Overlap suppression | Skip line ranges already fully present from another chunk of the same source version | Avoid paying twice for identical source lines |
| Optional short identifiers | Send request-local reference/version IDs and restore full hashes before validation | Reduce repeated metadata without rewriting source or edit text |

Python imports are **static hints, not a verified runtime call graph**. Dynamic
imports, arbitrary import paths, ambiguous modules and other languages are not
fully resolved. Added evidence can increase a request's size; the goal is better
task completion with fewer unnecessary turns, not smaller prompts at any cost.

The newer features have deterministic tests. They do not inherit an unmeasured
live performance claim from the earlier V2 experiment.

A [new local ablation](evals/local-planning-v1.json) found the needed definition
in 0/12 synthetic cases with lexical search alone, 8/12 with one import hop, and
12/12 with two hops. Adding the previously missing evidence increased aggregate
request size from 2,902 to 5,181 tokenizer units. That is a deliberate coverage
tradeoff, not a compression result.

On 12 noisy-log fixtures, structured failures retained the target detail in all
12 cases versus none for the previous log-tail approach. Their combined payload
was 2,198 bytes instead of 24,000: 90.8% smaller for this diagnostic component.
No chat model was called; this does not establish end-to-end task or cost savings.

### What the new memory and native-runtime tests show

Our [memory ablation](evals/semantic-memory-v1.json) used 8,000 synthetic vectors
and three fresh-process trials per algorithm. Median peak RAM fell from 111.8 MB
to 41.1 MB: **63.2% lower**, with identical returned IDs and scores. This compares
Stratum's old and new search implementations. It does not include loading a real
embedding model, and is not a claim about competitors' memory use.

The [native Pi experiment](evals/native-context-v1.json) uses actual Pi code and
a local scripted model to measure request overhead. For twelve independent
lookups, Stratum sent 12,316 wire-JSON tokenizer units versus 19,020 for Pi's
strongest tested configuration: one-line reads with a fresh session per question.
That is **35.2% less serialized input**, not an 80% reduction in a provider bill.
Keeping Pi's conversation history instead produced 36,444 units; the choice of
baseline substantially changes the apparent saving.

Sampled client process-tree peak RAM was 65.3 MB for Stratum versus 154.5 MB for
fresh-session Pi (**57.7% lower**), but Stratum took 1.501 seconds versus 0.469
seconds. These single-run timings exclude remote model latency, and memory
sampling can miss brief peaks. Different runtimes and configurations also affect
RAM; this is not an isolated test of context compilation. All scripted answers
matched, but no live reasoning, cross-question memory or coding skill was tested.

We kept the unfavorable results too: Pi initially beat Stratum on input size in
a two-question pilot, and the first filename-ranking change increased context
on the longer test. Those traces led to a corrected ranking rule and regression
tests. The [generated Python test report](evals/local-tests.json) records current
test counts and source hashes; native Pi/Oh My Pi plugin checks, 24 local-model
fact checks and 12 source-retrieval checks are recorded separately.

### Fewer calls while carrying findings between files

Suppose the model reads an invoice and must next inspect its linked credit note.
Previously it could spend one reply saving the invoice finding, another asking
for the credit note, and another answering. The new `advance` action saves the
cited finding and changes focus together. Later replies can cite that finding's
original evidence ID, but only while the source is still current and in scope.

On five [scripted linked-file tasks](evals/session-advance-v2.json), calls fell
from 39 to 22 and owned input from 22,435 to 13,652 units: **39.1% less input**.
The expected facts and citations were retained in both arms. This isolates
protocol overhead; it is not measured live-model or billing savings. On the
one-step control the feature adds 69 input units and saves no call. The earlier
native Pi input measurements above predate this larger action schema.

The [live check](evals/session-live-state-v1.json) passed the two-file answer and
citation checks without changing the sources. It still needed three calls: the
model re-read a saved claim before trusting it. The first attempt failed because
the model annotated citation IDs; we retained that failure, clarified the exact-ID
contract and fixed usage accounting for rejected replies.

We then implemented small, revalidated source excerpts alongside findings and
ran a [live control/quote comparison](evals/session-witness-live-v1.json). Both
arms finished correctly in two calls. Quotes added input: 1,027 → 1,116 owned
units, or 27,152 → 27,237 CLI-reported input tokens. **This experiment did not
improve efficiency**, so excerpts remain an opt-in session setting,
`"decision_evidence": true`, disabled by default.

An excerpt is copied from source bytes, not generated from the remembered claim.
It is bounded, scope-checked and invalidated by source changes; it does not prove
the claim is true. Current research gets budget priority. All retained source
versions are rechecked before sending a request, whether excerpts are enabled or
not. Exact short quotes can now be retained as findings themselves, with their
source location checked locally. Partial-line matches and paraphrases do not get
that classification. Source text can itself be wrong or incomplete: this does
not certify the conclusion.

The [first three-file pair](evals/source-memory-live-v1.json) and a
[shorter-protocol, reverse-order pair](evals/source-memory-live-v2.json) both
returned correct answers, but every run took three calls and quote memory added
input. **We have not proved that this memory change saves tokens.** Its demonstrated
benefit is distinguishing copied source data from model-written claims.

### What the outside review changes

The review correctly prioritizes whole-task economics, stronger comparisons and
production hardening. It does not establish that removing the CLI transport
would save 85–90%: local token estimates and provider-reported usage cannot be
subtracted to identify an exact amount of removable overhead. A direct HTTP
adapter already exists, but both comparison arms must use the same transport and
model before attributing a saving to Stratum.

We track remaining gaps and a fair 50% experiment in the
[review response](docs/OUTSIDE_REVIEW.md). Operator time, indexing amortization,
broader task quality, execution isolation and actual billing remain open gates.

### Smaller identifiers, unchanged validation

Full cryptographic references are useful to local software but expensive to keep
repeating in a model prompt. An experimental adapter option sends shorter opaque
IDs and restores the full values before Stratum accepts citations or edits.

```mermaid
flowchart LR
    A[Full local hashes] --> B[Request-local short IDs]
    B --> C[Model proposal]
    C --> D[Restore full hashes]
    D --> E[Normal source and edit checks]
```

An [offline replay](evals/compact-ids-v2.json) of five captured requests plus a
no-ID control used 3,549 input units instead of 3,791: **6.4% less**. Source text,
saved claims and edit bodies were unchanged; typed identifiers restored exactly.
This measures serialized request size, not a provider bill. It is unsuitable when
the task needs the literal hash values, and does not rewrite free-form text.

The [live edit smoke check](evals/compact-live-v1.json) passed three visible tests
in one call, without changing the original files. The live research check did
not finish within its three-call cap: the model kept rechecking saved claims.
Both results are retained. There is no demonstrated live task-level saving, so
`compact_ids` remains off by default. Smaller metadata cannot compensate for an
extra reasoning round; task completion remains the governing metric.

## 6. Examples

### Example: discover a dependency locally

Suppose `checkout.py` contains:

```python
from .policy import DISCOUNT_RATE

def calculate_total(amount):
    return amount * DISCOUNT_RATE
```

A name search may find `calculate_total` but miss `DISCOUNT_RATE`'s definition.
Stratum can follow the scoped relative import and include the definition-bearing
chunk from `policy.py` in the same bounded request. It does not import or execute
the module to discover that relationship. If two possible modules match, it
records ambiguity rather than claiming runtime resolution.

### Example: make a repair with explicit limits

From this checkout, after installation and model-login configuration:

```sh
.venv/bin/stratum --meter cl100k_base fix \
  'Fix add(a, b) to return the sum, including negative inputs.' \
  --root examples/coding-demo \
  --write arithmetic.py \
  --run business-demo-001 \
  --budget 3000 \
  --total-input-budget 6000 \
  --max-rounds 3 \
  --dependency-depth 1 \
  --verify python3 verify.py '{report}'

.venv/bin/stratum report business-demo-001
.venv/bin/stratum status business-demo-001
```

This consumes model usage and produces a candidate, not an automatic source-tree
change. After reviewing its patch and checks, the explicit application command is:

```sh
.venv/bin/stratum apply-candidate business-demo-001
```

The input cap covers Stratum-owned tokenizer units, not an exact provider bill.
An [offline demo](examples/coding-demo.json) uses a deterministic adapter instead
of a live model. See the technical README for its command.

### Example: do not call unknown usage zero

If one attempt reports 1,000 input tokens and a second times out without usage,
the report shows a known subtotal of 1,000 and an unknown total. It does not say
the run cost only 1,000 tokens or that the failed attempt was free.

## 7. How we would establish a competitive advantage

```mermaid
flowchart TD
    A[Freeze tasks, checkouts and acceptance tests] --> B[Match model, limits and tool permissions]
    B --> C[Run native harness and Stratum arms]
    C --> D[Grade outcomes with withheld checks]
    D --> E[Count failures, tokens, latency and costs]
    E --> F{Quality preserved and cost improved?}
    F -->|Yes| G[Publish a scoped advantage claim]
    F -->|No| H[Investigate and improve]
    H --> A
```

The competitive ambition is strong: a better verified outcome per unit of spend.
The evidence required is equally strong. We need larger, independently graded
tasks; long repair sessions; multi-file and multi-language changes; adverse
retrieval cases; and native harness baselines under matched conditions.

An 80% reduction is a target for context-heavy workloads, not a universal promise.
An already concise task has less removable context. A harness must not “win” by
using a weaker grader, ignoring failures or counting only its most favorable costs.

## 8. Adoption, trust and limits

Start with a noncritical repository, narrow writable paths and trusted acceptance
tests. Review candidate patches. Track cost per successful outcome alongside
failure rate and reviewer effort. Expand scope only when the evidence supports it.

- Source indexing and state storage are local. Selected evidence goes to the
  configured model provider; “local” does not mean no data leaves the machine.
- Environment/generated-file exclusions are not a comprehensive secret scanner.
- The candidate copy is not an OS sandbox. Verifiers execute project code on the
  host. Untrusted code needs external execution isolation.
- Applying multiple files is not atomic. Interrupted or conflicting application
  needs explicit reconciliation; saved originals do not constitute automatic rollback.
- Verification checks observed content/mode snapshots and executed tests. It does
  not prove tests cover every requirement or protect against hostile test code.
- Workflow scheduling is serial. Garbage collection, broader language graphs,
  assisted recovery and production deployment controls remain future work.

**Bottom line:** we have a working harness and encouraging early evidence. The
business case is reducing avoidable model work while retaining auditable quality.
The next step is proving that advantage on harder, representative workloads—not
claiming that three successful examples beat every competitor.
