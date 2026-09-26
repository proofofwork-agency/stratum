# Task register

Updated 2026-09-23. The prior Astra quota note is historical. The user directed
the independent factorial study to `gpt-6-sol` and later explicitly authorized
an OMP Astra-default test and then its full paired comparison.
The independent Sol study completed 48/48 runs with complete reported usage:
[final audit](audits/2026-09-23-factorial-sol-final.json),
[frozen protocol](audits/2026-09-23-factorial-sol-protocol.json), and
[result summary](audits/2026-09-23-factorial-sol-results.json).
The old V2 study remains incomplete at 36/48 and is retained without mixing its
different model into the Sol results.

This register preserves the supplied reviews and suggestions; listing a task is
not authorization to ship it or a claim it is implemented. Background/rationale:
[RESEARCH_NOTES.md](RESEARCH_NOTES.md). Runtime map:
[ARCHITECTURE.md](ARCHITECTURE.md). Wider gates: [ROADMAP.md](ROADMAP.md).

## Frozen study handoff

The final Sol audit was run with `--check-source --require-complete` before any
measured source changed. It verified 48 row files, usage arithmetic, the protocol
hash and the frozen source hashes. The complete study selected no new default:
`substring-plain` solved 11/12 at 148,192 all-attempt tokens;
`substring-locations` also solved 11/12 but used 152,043 tokens;
the unified arms solved 1/12 and 2/12. Both versions of the catalog and all
failed/abstained outcomes remain retained. Current product changes therefore do
not rewrite or extend this study. Local raw run artifacts are under
`.stratum/factorial-live-v3-sol`; the old V2 failure evidence remains under its
own directory and [interim audit](audits/2026-09-22-v2-interim-audit.json).

## P0 — finish measurement before feature expansion

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| M01 | Freeze 10–15 Python/TypeScript tasks; half multi-file, two short controls, two misleading-search cases | Twelve tasks frozen before live inference, ten multi-file. Authored development set, not independent real-repo benchmark. Audit actual retrieval and treatment exposure. |
| M02 | Freeze hidden acceptance checks, success/abstention criteria and acceptable quality loss | Implemented parent-owned grader; checks/reference fixes absent from model packets. Zero paired success loss. Same-user secrecy/adversarial soundness not claimed. |
| M03 | Four matched arms: substring/unified × failure_context off/on | Completed as a separate 48/48 `gpt-6-sol` study with all failed and abstained rows retained. V2 remains an incomplete historical study under its original model and is never pooled. |
| M04 | Thin direct HTTP via `stratum.model`, pinned model; retain CLI as overhead study | HTTP adapter exists; user selected subscription delegate for this study. All four arms use it. Future HTTP comparison must be a separate matched experiment; no meter subtraction or mixed-transport attribution. |
| M05 | Counterbalance order, control cache, pin model and settings | Balanced Latin-square order and requested model/effort frozen. Returned ID recorded. Immutable model snapshot and controlled cold/warm caches NOT established; stratify observations and label limits. |
| M06 | Count whole-task input + output + failed attempts/retries, calls and wall time | The [Sol final audit](audits/2026-09-23-factorial-sol-final.json) validates complete reported usage for all 48 rows, including failures and abstentions. Cache hits are a subset of input; reasoning is included in output. V2's null receipts remain unknown. |
| M07 | Dollar cost per successful task with configurable price table | Existing HTTP optional pricing is an estimate. Subscription execution has no per-call dollar receipt. Keep dollars null; future price configs must include cache/read/write/reasoning semantics and failures. |
| M08 | Promote only the measured winning default | Sol study complete; no alternative passes the preregistered gate. `substring` remains default. This authored N=12 study is not population proof. |
| M09 | Replace weak full-replay baseline with Pi's real targeted-read agent loop | Pending independent workload and host integration. Existing native scripted comparison is not a live competitor win. |
| M10 | Larger N (~30 or more), repeated seeds/runs, uncertainty, adverse/heldout/unfavorable cases | Next evaluation stage after frozen study. Select before observing ranker failures; separate task author from outcome adjudication where possible. Include long-horizon and non-code work. |
| M11 | Record indexing/embedding cost, local I/O/CPU/energy, storage, human review and maintenance | Not a complete ledger. Measure cold setup vs amortized repeated tasks and time per correct task; do not turn partial token accounting into TCO. |
| M12 | Publish every failed/aborted trial and one evidence index with generated numbers | V1/V2 remain retained separately. The Sol [protocol](audits/2026-09-23-factorial-sol-protocol.json), [results](audits/2026-09-23-factorial-sol-results.json) and [audit](audits/2026-09-23-factorial-sol-final.json) are portable summaries; local raw per-run logs remain under `.stratum/`. Subscription dollar cost and setup cost are not inferred from token receipts. |

## P1 — only changes supported by the completed measurement

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| E01 | Strict context diffs with version preconditions and writable whitelist | Implemented opt-in, numbered current-request evidence, exact old ranges, no fuzz. Limits currently 64 hunks/file and 20 edited paths/proposal. Measure real acceptance/repair rates before making default. |
| E02 | Hunk-format education and exact mismatch/rebase hints | Pending. Live traces already include malformed final-line termination. Diagnose after freeze; bounded current versioned excerpts only, no fuzzy application or post-hoc rescue of failed trials. |
| E03 | Per-run/session seen registry to avoid re-reads | Deferred and not automatically sound. A stateless model does not retain omitted bytes. Require acknowledged receiver state or actual evidence; hashes/previously-seen flags alone cannot relax current visibility. |
| E04 | Transactional-looking apply: stage every file, preserve conflicts, assisted abort/accept | Pending design. Distinguish recoverability from atomic visibility; inject mid-apply/crash/concurrent-writer faults. No automatic replay or overwriting newer human edits. |
| E05 | Delete/rename patch operations | Explicitly parked until authorization, snapshot and recovery semantics exist. Empty-file content is not unlink. |
| E06 | Stop copying 200 MB / overlay writable files / reindex only changes | Explicitly parked. Enforce read-only base before overlay work; never use hard links as write isolation. Measure copy/index cost first. |
| L01 | TypeScript definitions/import following beside Python; later Rust | Pending measured need and maintained tree-sitter/LSP contract. Unresolved stays unresolved; no regex presented as a call graph or ad-hoc ranker tuning to fixtures. |
| L02 | Improve first-shot retrieval to avoid repair calls; fuse dependencies/semantic/failure locations | Mechanisms partly exist, location targeting opt-in. Measure evidence recall and actual hint exposure, wrong edits/abstentions and total task outcomes. No new retrieval during this study. |
| L03 | Richer source mapping beyond Python/JS traceback patterns | Pending parser/diagnostic contract and exact source identity. Unknown/excluded/out-of-scope frames must not resolve. |
| L04 | Incremental refresh using mtime/size/hash hints | Deferred. mtime/size can be unchanged despite different content; never skip authoritative byte checks at citation/edit/verification boundaries. Benchmark real I/O before changing freshness invariants. |
| L05 | ANN / sqlite-vec / usearch / HNSW beyond exact 20k semantic cap | Explicitly parked; no new vector index in this cycle. Optional native dependency is not zero runtime dependencies. Require recall, memory, index-build and correct-task economics. |
| L06 | Persistent embedding/model startup amortization and storage GC | MCP persistence exists; fuller amortization/retention measurements pending. Preserve audit evidence; destructive retention needs explicit policy and authority. |

## Context, compaction and model routing — separate later ablations

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| C01 | Compaction and autoclear | Standalone fresh compilation already avoids raw transcript replay; evaluator uses fresh ephemeral threads. Audit logs remain. Later compare targeted history+compaction, reset+handoff and fresh compiler under matched quality and complete cost. |
| C02 | Required objective, requirements, accepted findings and unresolved questions survive clearing | Existing objective/budget/freshness checks; broaden long-horizon tests. Fail explicitly if required state cannot fit. Do not turn clear into memory loss or silent audit deletion. |
| C03 | Pi transformContext history replacement / hydration tool | Separate deferred host project. Preserve pending tool-call/results, mandatory host/system instructions and access controls. Existing research/expand plugins do not prove history replacement or token savings. |
| C04 | Prefix-stable request order for cache reuse | Deferred experiment. Cache hits may change price/latency, not necessarily context size. Measure provider behavior; no guaranteed fixed discount. |
| C05 | Smaller per-phase schemas and tighter output formatting | Some coding/research specialization exists; finer specialization pending controlled whole-task ablation. Count schema/numbering overhead and extra repairs. |
| C06 | Compact request-local IDs | Implemented opt-in; retain the small/negative results. No further tuning before stronger task evidence; preserve types, identity, source text and stale-reference rejection. |
| C07 | Exact quotes as findings, optional witness excerpts, fewer rereads | Implemented source-value grades; excerpt additions off by default. Live small-task pairs did not save calls and increased input. No claimed efficiency win; test longer tasks separately. |
| C08 | Fewer model control calls via combined advance/local scheduling | Implemented research `advance`, local mechanical work and caps. Scripted call savings are not a general live outcome result; retain negative live reread behavior. |
| C09 | Jev (TypeSafe.ai) model routing | Researched in JEV.md; not installed/called. Confidence or advertised price is not probability of coding success. Include routing call, misroute, escalation, latency and correct outcomes. |
| C10 | Syntra decision/routing runtime | Source-level routing/replay review stored in RESEARCH_NOTES.md. Borrow shadow evaluation/gates conceptually; no integration now. Demo rewards/costs are scripted, not live-provider savings. |
| C11 | Cheaper/smaller model routing and GLM fallback | Only separate frozen comparisons after one-model evidence. Current study uses existing Codex plan; no key discovery/call needed. Validate official supported-tool scope and endpoints before GLM use. |
| C12 | Global 50%/80% reduction and “beats every harness” | Unproven goal. Name baseline, meter, workload, quality and uncertainty; do not forecast savings from incompatible token meters or authored N=3 results. |

## Execution, verification and evidence safety

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| S01 | Reuse Headless OS containment instead of rebuilding it | Headless's current public `exec` is a contained agent-run interface, not a generic verifier-argv wrapper. No Stratum verifier integration or containment probe has been performed. A future adapter needs explicit argv/snapshot/lease/receipt semantics and fail-closed required containment; do not relabel the trusted byte-copy test path a sandbox. |
| S02 | Apply UltraBrain verifier/signing separation lesson | The frozen evaluator owns expected values/JUnit outside candidate interpreter. New opt-in `stratum-oracle-verify` keeps expected values and JUnit on the host and runs JSON-callable Python functions in a restricted Docker container. Arbitrary verifier commands and same-user host attacks remain open; do not claim universal adversarial soundness. |
| S03 | Controlled candidate report-forgery regression | The historical [audit](audits/2026-09-22-verifier-forgery.json) records a false `verified_candidate` through the old generic verifier. The [Docker boundary audit](audits/2026-09-22-oracle-boundary.json) rejects the exact forged source. The current `stratum fix` and `stratum code` CLI paths require the parent-owned Docker oracle; [clean wheel smoke](audits/2026-09-23-wheel-smoke-final-macos-py312.json) exercises correct and forged candidates through the default `fix` command, requires rejection and no host marker. The low-level Python `CodingRun` API still accepts operator verifier argv for experiments and is not a safe adversarial verdict API. |
| S04 | Adversarial retrieved instructions: edit verifier, declare tests passed, cross-scope hash | Scripted forbidden-verifier-edit test exists; scope/staleness tests exist. Publish precise coverage; add missing combined cases and real-model injection evaluation separately. Policy text is not an injection-proof boundary. |
| S05 | Cairn-style contested claims / insufficient vs unresolved evidence | Source studied, no integration. Preserve conflicting qualifications without fabricated majority resolution. Fresh bytes, source independence and semantic support are separate. |
| S06 | Umwelt Impact for change/test prioritization | Umwelt is reference material, never a runtime, install or product-gate dependency. Opt-in `stratum-impact` orders the complete local `unittest` universe by changed test file and direct static import, keeping unmapped tests unknown. `stratum-impact-verify` runs priority tests in a bounded byte copy, then the full suite on the original checkout and records outcomes and time; the [current shadow audit](audits/2026-09-23-impact-shadow.json) passed 8 priority tests for `stratum/oracle/fix.py` plus all 184 full-suite tests. External state can still cross phases; no OS containment or coverage ingestion. Measured benefit across real failures and repositories remains pending. The frozen model experiment is unchanged. |
| S06a | Oh My Pi plugin after standalone product gate | The [compact-tool five-pair OMP Astra comparison](OMP_PLUGIN_EVAL.md#compact-tool-paired-result) completed after the standalone gate: 5/5 correct in both arms; Stratum used 28.4% fewer reported tokens, with estimated cost 18.1% lower and wall time 28.2% lower. The earlier adapter-signature failure and `--no-tools` prompt-overhead failure remain separate. This is a small authored retrieval set, not proof of general cost reduction or coding-task gain. |
| S07 | IRO cost-aware next observation | Design concept retained; no learned controller. Evaluate uncertainty reduction against actual retrieval/repair cost rather than a new layer of model overhead. |
| S08 | Actweave real-call recording and strict replay | README/contract studied; not integrated. Preserve inputs/tool/results/model settings; replay drift checks do not prove unrecorded sampling knobs match. |
| S09 | Cog capability-matched economics | Principle retained; no index/currency feature. Frozen quality basket and real receipts; subscription calls prove execution, not marginal price. |
| S10 | Secret exposure, remote scopes, authorization and multi-tenant boundaries | Current indexing is not a secret scanner; remote models see selected text. Explicit source scoping/review required. Authz server and hostile same-user defense not implemented. |
| S11 | Leases, outside-editor races and reconciliation | Single-host POSIX lease does not lock outside editors or distributed writers. Test real conflicts; expose interrupted effects rather than replay. |
| S12 | Bounded retries, rate-limit handling and retry accounting | No hidden provider retries in HTTP adapter; don't add retries to this experiment. Future retry policy needs idempotency/uncertain-effect semantics and all-attempt usage. |
| S13 | Candidate package shadows host model adapter | Historical [audit](audits/2026-09-23-adapter-shadow.json) reproduced a host marker and false verified result in the old path. The current runner launches adapters outside candidate cwd; supported `fix` uses `-I -m`, and `code` rejects a non-isolated installed Stratum module adapter. Clean wheel smoke requires no host marker. |

## Packaging, operations and documentation

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| O01 | Git repository and useful history | Initialized 2026-09-22 with user authorization: `../stratum-paused` holds `main` (frozen paused-state snapshot) and this worktree holds the `finish` branch. History starts at the paused snapshot; run artifacts stay untracked under `.stratum/` by design. |
| O02 | CI with rg and Python 3.11/3.12/3.14 | Workflow defines Linux/macOS × Python 3.11/3.12/3.14, with Docker oracle checks and a clean wheel smoke on Linux. Final local suites each ran 184 tests with zero skips, zero failures and identical source hashes: macOS [3.11](audits/2026-09-23-final-suite-macos-py311.json), [3.12](audits/2026-09-23-final-suite-macos-py312.json), [3.14](audits/2026-09-23-final-suite-macos-py314.json); Linux [3.11](audits/2026-09-23-final-suite-linux-py311.json), [3.12](audits/2026-09-23-final-suite-linux-py312.json), [3.14](audits/2026-09-23-final-suite-linux-py314.json). Hosted CI has no remote to run against yet. |
| O03 | Formatter/typechecker config, annotations already present | Pending scoped setup; no framework rewrite. Preserve the strength of small modules and avoid unrelated mechanical churn. |
| O04 | Clean package/workbench boundary, ignore venv/egg-info/node_modules/eval caches | The final pure-Python wheel SHA and six clean install receipts are linked from the [product gate](PRODUCT_GATE.md). All 28 package Python files match source. The smoke covers six CLIs, Docker doctor, correct/incorrect oracle outcomes, `stratum code` candidate promotion, default `stratum fix` scripted repair, exact verifier-forgery rejection, no candidate adapter import and no Umwelt dependency. Local Linux smokes use a host-shared temporary directory for the host Docker daemon. Registry publication remains a separate outward action. |
| O05 | stratum doctor for rg, SQLite FTS5, Python, optional tokenizer | `stratum-doctor` probes Python >=3.11, actual SQLite FTS5 create/query, and `rg --files -0`; tokenizer, Bun and Docker oracle image become required by flags. It auto-installs nothing and has focused failure-path tests. Local CLI and a separately installed wheel pass; hosted CI remains to observe. |
| O06 | CLI phase progress: index, verify, call n/N, stalled | Pending runtime change. Evaluator prints task start/end only. Use stderr, keep JSON receipt source-of-truth and model packets unchanged. Includes the explicit stop-after-current-task flag, which is frozen out until 48 rows exist (freeze hash covers `evals/factorial.py`). |
| O07 | Short README, three-command start, evidence table; consolidate lab index | Current README/architecture updated; full condensation/eval index remains pending. Detailed review archive belongs in separate MD, per user's correction. |
| O08 | Generated test counts, not prose duplicates | Fixed stale 118-test sentence in OUTSIDE_REVIEW.md. README links generated local-tests.json. Local receipt generation now hashes nested Stratum source too; regenerate tracked `evals/local-tests.json` only when publishing a dated evidence snapshot, not from an unrelated CI environment. |
| O09 | Technical/business overview with Mermaid and examples | TECHNICAL_V1_HARNESS.md (formerly BUSINESS_README.md) exists. Keep diagrams and local links validated; synchronize claims through artifact links, not copied headline numbers. |
| O10 | Preserve negative results and explicit non-claims | Ongoing requirement: no universal savings, production readiness, new-mechanism novelty, atomic apply or plugin history-savings claims without corresponding evidence. |

## Remaining scope

No new routing, LSP/ANN, copy-on-write, delete/rename, recovery engine or runtime
compaction was added. Hosted CI and package publication remain outside the local
receipts. Unreal Agent research is recorded separately in
[UNREAL_AGENT_RESEARCH.md](UNREAL_AGENT_RESEARCH.md); it adds no runtime dependency.
