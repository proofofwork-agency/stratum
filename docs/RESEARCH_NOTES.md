# Research and review handoff

Recorded 2026-09-21. **Paused at the user's request.** This is the detailed
research/suggestion archive, not a feature announcement. The executable follow-up
list is [TASKS.md](TASKS.md); current mechanisms are in [ARCHITECTURE.md](ARCHITECTURE.md).
The README intentionally contains only a pointer to this material.

## Decisions at the pause

- Keep Stratum a standalone context-owning coding/research harness, with retrieval
  plugins as a separate integration surface. It is not a Pi/DeepSeek fork.
- Measure substring/unified × failure locations off/on before changing defaults.
  Substring remains default. No runtime optimization is justified by response
  size alone; quality and the whole task are the denominator.
- The user selected the sibling OpenCode Codex delegate and coding subscription.
  All arms use that route; do not relabel it direct HTTP, native OpenCode execution
  or measured dollar savings. GLM is a possible separately evaluated fallback,
  not permission to switch the model in the middle of a pair.
- Fresh requests and fresh provider threads are already part of this experiment.
  No extra compaction, autoclear, memory registry or routing factor was added.
- Stop ContextRelay communication: the user reported it down and explicitly
  requested no further coordination through it. No new ContextRelay messages
  were sent after that instruction. No git initialization, commits or publication
  were performed.

## Live evidence and interruption state

The task text, smoke and withheld acceptance cases were fixed before live
inference: twelve authored compact tasks, six Python/six TypeScript, ten multi-file,
two short controls and two legacy-code distractors. This is larger development
evidence, **not independently selected real-repository evidence**. Node executes
the TypeScript; it does not type-check it. An actual misleading first retrieval
and usable failure-location hints are observations to audit, not assumed facts.

`evals/factorial.py` freezes source hashes, limits, model, order and criteria.
V2 uses a balanced Latin-square order, medium reasoning, three calls per task,
16,000 owned UTF-8 bytes per request, and identical transport in all arms. The
model ID is requested and observed as `gpt-6-astra`; an immutable provider model
snapshot is not established. Existing Pro/ChatGPT authentication was confirmed
through the delegate's supported probe; no credential files were needed.

The initial V1 bridge rejected `userMessage` lifecycle events because the delegate
groups them under its coarse `tool` event kind. Seven failed runs, answers and
usage were retained. A narrow event-filter regression test precedes V2. The tasks
and their expected answers did not change. V1 is instrumentation failure evidence,
not a loss attributable to either edit format; its consumed usage is still cost.

V2 first paused with **23 of 48 runs recorded**, after
`py-retry-policy-substring-plain`. The existing admission guard stopped before
the next task with `PAUSED-BY-OPERATOR.md`; that stop did not start or fail
`py-retry-policy-unified-locations`. A later resume recorded 13 more rows,
including transport failures. The current state is **36 of 48 rows** with the
source and task freeze unchanged. See the [interim audit](audits/2026-09-22-v2-interim-audit.json)
and the [frozen study handoff](TASKS.md#frozen-study-handoff). That V2 run is
historical; a separate GPT-6 Sol study completed 48/48 runs.

Artifacts remain local in `.stratum/factorial-live-v1/` and
`.stratum/factorial-live-v2/`: protocol, preflight, results, per-run states,
requests/responses, usage and candidate verification. Do not publish partial
arm totals as a winner. Early traces include strict unified-format rejections
(including a missing final newline) and unsuccessful multi-round research on the
invoice task. These are diagnoses to finish after the study, not changes to make
mid-study. Locations are not guaranteed to have been exercised on every task.

The preregistered candidate-default gate is a complete study, complete usage,
no contaminated transport/tool runs, no paired success losses against
substring/plain, and at least 10% lower all-attempt input+output per success.
Failures and abstentions count. No default changed. Cache hits/zero hits/unknown
are recorded separately; fresh threads do not establish cold provider caches.

## Headless — inspected implementation, not integrated containment

Sibling: `../headless` relative to `ds/`.

Inspected sources:

- [Containment specification](../../../headless/website/docs/concepts/containment.md)
- [OS sandbox implementation](../../../headless/src/runtime/os-sandbox.ts)
- [Backend process contract](../../../headless/src/runner/backend-process.ts)
- `../headless/package.json` and repository instructions. The local package is
  `@proofofwork-agency/headless` 1.1.0, private, Bun-based; it is not a zero-runtime-
  dependency Python library to silently vendor into Stratum.

### What the inspected design actually provides

Required containment is the default and fails with `CONTAINMENT_UNAVAILABLE`
when it cannot establish its controls. `--unsafe-no-sandbox` is explicit and
marks unsafe evidence; autonomous goals/workflows do not silently take that path.
Tool-approval bypass is a separate axis and does not disable the outer sandbox.

On macOS, a default-deny Seatbelt profile grants scoped read/write/process/network
access. `probeDarwinSandboxWriteDenial()` checks a successful control read,
nonzero denied-write exit and absence of the denied file. The source implements
those checks, not merely “sandbox-exec exists.” A write worker gets a leased
worktree; the primary checkout and worktree `.git` pointer remain write/link
denied. Credential paths are read-denied. Native-login networking allows outbound
IP, explicitly reported as `native-direct-unrestricted`; it is not provider-domain
egress allowlisting. Broker mode restricts access to the selected local broker.

On Linux, the documented path uses bubblewrap, namespaces, exact writable binds
and inherited seccomp denying AF_UNIX, including an alternate-ABI probe. The host
root is read-only bound, **not hidden**. Real home/temp/runtime and discovered
credential paths are masked, but other daemon-user-readable files remain in the
trusted read surface. The Linux host-read acknowledgement is disclosure, not a
technical mitigation. A dedicated OS user/container/disposable host is needed
for a smaller trust boundary. Windows required containment is unsupported.

Teardown is explicitly best-effort process-group TERM/KILL, not proof that every
descendant dies: a `setsid` descendant can survive with inherited allowed reads,
CPU and existing descriptors. Broker and cooperation leases are revoked before
terminal publication. OS, Bun, Git, daemon, sandbox components and executable
resolution remain trusted. Selected model providers still receive supplied context.

Headless's inner Codex `danger-full-access` in required macOS mode deliberately
avoids nested Seatbelt; the **outer** Headless sandbox remains the authority.
That flag alone is neither proof of host access nor permission to remove outer
containment in Stratum.

### Candidate integration seam and acceptance tests

`BackendSandboxBuilder` wraps trusted argv and returns command, cleanup,
`sandboxed`, reason, network and credential-access evidence. `runBackendProcess`
accepts containment mode and an execution supervisor. These are useful seams to
evaluate; no stable Python subprocess-wrapper API was proven or installed here.

Proposed spike: run an operator-defined Stratum verifier through a bounded
Headless-owned execution contract, keeping source snapshot, allowed paths,
deadline, network mode and raw receipts explicit. Require a denial probe, refused
fallback, original-tree write denial, bounded output, cancellation and preserved
uncertain-effect state. Keep integration approval/promotion separate from executing
a candidate. Test supported platforms independently. Do not start a daemon, alter
project trust, copy worktrees or claim OS protection as a side effect of research.

No Headless demos, daemon, containment tests or full suite were run in this review;
the findings above are source/document inspection. In particular, importing a
profile builder is not evidence that this machine enforced its profile.

## UltraBrain — verifier ownership is independent of host containment

Sources: [README](../../../thinktank/concepts/ultrabrain/README.md) security sections
and [judge.py](../../../thinktank/concepts/ultrabrain/ultrabrain/verify/judge.py)
trust-boundary discussion. No training, certification ledger or parked experiment
was resumed.

The project documents candidate code sharing an interpreter with verdict state,
then forging apparent success through reflection/frame access. Its later HMAC
channel addresses some post-execution tampering but does not solve a worker that
executes both candidate and signer: candidate code can alter what gets signed.
Its own source explicitly retains `adversarial_soundness=False`. An outer sandbox
protects the host; it does not separate a candidate from the oracle inside one
address space. Signing an attacker-controlled verdict is not trusted verification.

Implication for Stratum: a frozen verifier file and parsed JUnit are useful for
ordinary coding, not sufficient against malicious project code. The existing
scripted injection test proves forbidden verifier edits are rejected, **not** that
a candidate imported by the verifier cannot forge its report. The controlled
[Stratum report-forgery probe](audits/2026-09-22-verifier-forgery.json) has now
reproduced false acceptance in a temporary fixture: an incorrect candidate
monkeypatches JUnit writing and `sys.exit`, producing three fabricated passing
cases and exit 0 while the protected verifier file stays unchanged. No model
call was involved. This blocks a production verification claim.

Applied narrowly to the new evaluator: expected values, comparison and JUnit
writing live in a parent process, while a child only returns values. The hidden
cases/reference fixes are outside the indexed candidate and model packet. This
reduces shared-interpreter verdict access, but both processes still run as the
same host user. It is not an adversarial oracle service, isolation certification,
secret scanner or proof of complete test coverage.

## Cairn — current source bytes do not prove a conclusion

Sibling `../llm`, code under `cairn/`. Inspected
[README](../../../llm/README.md), [validator dimensions](../../../llm/cairn/validator.py)
and [brain verdict handling](../../../llm/cairn/brain.py).

The validator separates byte identity, provenance, mechanical validity, source
independence, semantic support and adjudication. `verdict` distinguishes
`INSUFFICIENT` (nothing witnessed) from `UNRESOLVED` (conflicting/quarantined
validity), avoiding a winner manufactured by majority or confidence-weighted
merging. Time-disjoint changes are not automatically contradictions. Predicate
semantics and precision differences matter; string inequality alone is not a
general contradiction test.

Potential adoption: explicit contested/unresolved research findings alongside
source freshness, preserving qualifications and conflicting evidence across fresh
requests. Do not import Cairn's model training, assume its experimental abstention
works generally, or upgrade Stratum's `answered_unverified` to truth merely because
a source hash matches. No Cairn component was integrated.

## Umwelt, Actweave, IRO and Cog

| Project / inspected source | Useful idea | Limit / decision |
|---|---|---|
| [Umwelt Impact architecture](../../../umwelt/docs/architecture/umwelt-impact-v1.md) | Change impact, test ordering, bounded evidence packets | Explicitly a target architecture, not a fully shipped end-to-end product. Keep unknown/unmapped tests and the full-suite oracle; prioritization is not test omission. |
| [Actweave README](../../../actweave/README.md) | Record actual model/tool boundaries, strict keyless replay and drift failures | Real implementation now at `../actweave`. Prompt/tool/result matching is useful; sampling knobs are not all included in default matching. Not proof of identical inference, and not integrated here. |
| [IRO design](../../../thinktank/concepts/iro/new-llm-loop/DESIGN.md) | Choose the next observation by expected uncertainty reduction minus cost; preserve anomaly signals | Concept architecture/ablation target, not demonstrated Stratum savings. No new learned search controller. |
| [Cog README](../../../thinktank/concepts/cog/README.md) | Compare costs at a frozen capability, not just nominal tokens | Its documentation distinguishes posted quotes from receipted executable prices. Subscription-backed execution is not a price receipt. No currency/index machinery adopted. |
| ContextRelay / earlier research log | Scoped coordination, evidence packets, retrieval evaluation | Previously studied, not a mandatory runtime dependency. Coordination explicitly disabled by user for this work. |

## Syntra — routing research, not another dependency

Reviewed repository tree `15f5441d5f4e1767e2735b1a1717e77db5520e8a` on
2026-09-21. Read-only inspection; no installation, service, compilation or demos
were executed. This is a focused assessment of routing/measurement, not an audit
of the project's scientific demos or whole runtime.

Syntra is an application-side decision runtime: applications provide allowed
choices and feedback, then execute the selected action themselves. Its use is
complementary to a coding harness rather than a replacement for Stratum's evidence
compiler or source-version checks. [Repository overview](https://github.com/ashhart/Syntra)

The inspected selector implements weighted choice, epsilon-greedy, UCB1,
Thompson sampling and softmax, with configurable reward/statistics handling.
These are concrete routing mechanisms, not evidence that a particular coding
model will pass a task or that routing saves tokens.
[Selector source](https://github.com/ashhart/Syntra/blob/15f5441d5f4e1767e2735b1a1717e77db5520e8a/src/learning/selection.rs)

The useful transfer is **shadow decisions followed by explicit promotion gates**:
paired coverage, reward, cost, latency and per-segment regression checks.
`replay.rs` computes a normal 90% interval over paired reward differences;
small/nonrepresentative workloads still limit inference. These gates depend on
valid supplied outcomes, not an independent oracle magically created by replay.
[Replay source](https://github.com/ashhart/Syntra/blob/15f5441d5f4e1767e2735b1a1717e77db5520e8a/src/replay.rs)

Crucial limitation: the governed LLM-routing demonstration supplies deterministic
reward, latency and cost tables and trains desired actions with scripted feedback.
It does not establish real-provider coding savings. Its final “beats baseline”
message is about that constructed demonstration. Do not reuse its numbers as
evidence for Stratum.
[Demo source](https://github.com/ashhart/Syntra/blob/15f5441d5f4e1767e2735b1a1717e77db5520e8a/examples/demo-governed-llm-routing.sh)

Decision: retain shadow-mode/gate ideas in the backlog; do not add Syntra or Jev
to this factorial experiment. First collect trustworthy task outcomes. See the
existing [Jev research](JEV.md) for that separate provider assessment.

## GLM fallback and subscription accounting

The official Z.AI integration documentation distinguishes Coding Plan endpoints:
OpenAI-compatible chat uses `https://api.z.ai/api/coding/paas/v4`, Anthropic uses
`https://api.z.ai/api/anthropic`, and Responses uses `https://api.z.ai/api/v1`.
It also limits plan benefits to listed supported tools/environments; a compatible
JSON schema alone does not establish authorization for an arbitrary custom client.
[Official integration scope and endpoints](https://docs.z.ai/devpack/tool/others)

At review time the official plan page lists GLM-5.3/5.3-Flash and automatic routing
of older model IDs. Any future study must record requested **and returned** model
IDs, rather than calling an alias an immutable pin.
[Official plan documentation](https://docs.z.ai/devpack/overview)

GLM was not called and no GLM key was needed/discovered: the preferred Codex
subscription route worked. No API key is stored in these notes. Before using a
fallback, validate its supported integration and pricing/plan scope, freeze a
separate experiment and keep both arms on that same model/transport.

## Review corrections that must survive the handoff

1. The historical 59,900 → 41,880 CLI-input comparison and 20,762 → 2,753 local
   `cl100k_base` units are different meters. Their subtraction does **not** prove
   93% removable framing, nor predict 60–90% savings from HTTP.
2. Count schemas, numbered excerpts, protocol text, output, failures and extra
   rounds. The offline 3,033 → 921 response units came with 1,170 → 1,692 protocol
   units and omitted live repair behavior. It does not justify a default change.
3. Full-workspace replay is not an efficient native harness. A scripted native Pi
   comparison exists, but live independent-task comparison remains open.
4. Report cached tokens separately without double-counting input; cached context
   still occupies context. Missing usage/cost/reasoning stays unknown, not zero.
5. Report author selection, small N, variance, heldout-test ownership and actual
   model/cache control. Withholding tests from prompts is not independence or OS
   secrecy. Retain bad trials and changed experimental versions separately.
6. Cost gaps include operator review/specification, indexing/embedding amortization,
   local CPU/I/O/energy, verification wall time, storage growth, provider retries,
   routing misses, retrieval misses, maintenance and recovery effort.
7. Evidence freshness is not semantic truth; “tests passed” is limited to the
   observed checks under their actual trust boundary. No security slogan closes
   arbitrary host execution, same-user interference or candidate/oracle sharing.
8. A series of renames plus rollback is not atomically visible multi-file apply;
   hard links are not safe candidate isolation. Never erase concurrent edits or
   replay uncertain effects to make a dashboard look complete.
9. Research is not integration. Every sibling component needs an explicit contract,
   threat model and tests; prior art is acknowledged. Universal 50%/80% savings
   and “beats all harnesses” remain aspirations, not results.

All supplied engineering suggestions, including intentionally deferred ones, are
enumerated with disposition and acceptance conditions in [TASKS.md](TASKS.md).
