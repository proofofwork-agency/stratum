# Task register and pause handoff

Updated 2026-09-22. **RESUMED 2026-09-22, stopped again by the Codex ChatGPT-plan
usage limit (provider retry 2026-09-27 04:17 local).** No further inference until
the quota returns; no ContextRelay contact. 36 rows are recorded and reconciled;
12 rows remain. Interim audit: [audits/2026-09-22-v2-interim-audit.json](audits/2026-09-22-v2-interim-audit.json).

This register preserves the supplied reviews and suggestions; listing a task is
not authorization to ship it or a claim it is implemented. Background/rationale:
[RESEARCH_NOTES.md](RESEARCH_NOTES.md). Runtime map:
[ARCHITECTURE.md](ARCHITECTURE.md). Wider gates: [ROADMAP.md](ROADMAP.md).

## Resume without replaying model calls

State after the 2026-09-22 reconciliation (interim audit:
[audits/2026-09-22-v2-interim-audit.json](audits/2026-09-22-v2-interim-audit.json)):

- 36 rows recorded in `.stratum/factorial-live-v2/results.json`: 23 valid
  edit-format outcomes (2026-09-21), 12 adapter transport failures, and 1
  reconciled transport failure. `ts-route-match-substring-locations` was
  interrupted mid-call by the usage limit; the user chose to author a retained
  failure row (see its `result.json` reconciliation block and
  `RATE-LIMIT-RECONCILIATION.md`) rather than replay it. Its directory stays as
  evidence. No admission barrier remains: the runner's walk reuses all 36 rows.
- All 13 failure rows carry null token receipts and stay in `results.json`.
  The 2026-09-22 resume attempt consumed no successful model output.
- Repositories: `../stratum-paused` is the `main` snapshot of the paused state
  (operator pause marker archived under `.stratum/archive/`); this `finish`
  worktree holds the live run state and the finishing work.

On or after 2026-09-27 04:17 local, from this worktree:

1. Probe the transport (expect `ready`, `chatgpt`, `app-server`):

   ```sh
   bun evals/delegate_adapter.ts --probe
   ```

2. Resume the frozen study. Existing rows are reused without charge; the 12
   remaining rows run fresh:

   ```sh
   .venv/bin/python -m evals.factorial --output .stratum/factorial-live-v2 --model gpt-6-astra --execute
   ```

Constraints while this frozen version completes: do not edit any file covered
by the freeze hash (`stratum/*.py` plus `evals/factorial.py`,
`factorial_cases.py`, `factorial_grader.py`, `delegate_adapter.ts`,
`delegate_events.ts`) — any edit makes the runner refuse to reuse the
experiment. Do not switch to GLM, reset failed run IDs, edit fixture text, or
change budgets. Preserve V1 separately; never pool versions into one paired
trial. Do not tune the hunk parser before 48 rows exist.

After 48 rows exist, in this order: final M06 audit superseding the interim
one; M12 portable report and eval index; then the explicit
stop-after-current-task runner flag (blocked until completion exactly because
the freeze hash covers `evals/factorial.py`).

## P0 — finish measurement before feature expansion

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| M01 | Freeze 10–15 Python/TypeScript tasks; half multi-file, two short controls, two misleading-search cases | Twelve tasks frozen before live inference, ten multi-file. Authored development set, not independent real-repo benchmark. Audit actual retrieval and treatment exposure. |
| M02 | Freeze hidden acceptance checks, success/abstention criteria and acceptable quality loss | Implemented parent-owned grader; checks/reference fixes absent from model packets. Zero paired success loss. Same-user secrecy/adversarial soundness not claimed. |
| M03 | Four matched arms: substring/unified × failure_context off/on | Implemented, 23/48 runs saved, paused. Complete without tuning or discarding losses. |
| M04 | Thin direct HTTP via `stratum.model`, pinned model; retain CLI as overhead study | HTTP adapter exists; user selected subscription delegate for this study. All four arms use it. Future HTTP comparison must be a separate matched experiment; no meter subtraction or mixed-transport attribution. |
| M05 | Counterbalance order, control cache, pin model and settings | Balanced Latin-square order and requested model/effort frozen. Returned ID recorded. Immutable model snapshot and controlled cold/warm caches NOT established; stratify observations and label limits. |
| M06 | Count whole-task input + output + failed attempts/retries, calls and wall time | Implemented task receipts/partial aggregates. Finish audit for missing usage, invalid proposals and transport errors. Reasoning/output and cached/input must not be double-counted. |
| M07 | Dollar cost per successful task with configurable price table | Existing HTTP optional pricing is an estimate. Subscription execution has no per-call dollar receipt. Keep dollars null; future price configs must include cache/read/write/reasoning semantics and failures. |
| M08 | Promote only the measured winning default | No change. Require full study, complete usage, no contamination, zero paired losses and ≥10% lower all-attempt tokens/success. Then review; single small study is not population proof. |
| M09 | Replace weak full-replay baseline with Pi's real targeted-read agent loop | Pending independent workload and host integration. Existing native scripted comparison is not a live competitor win. |
| M10 | Larger N (~30 or more), repeated seeds/runs, uncertainty, adverse/heldout/unfavorable cases | Next evaluation stage after frozen study. Select before observing ranker failures; separate task author from outcome adjudication where possible. Include long-horizon and non-code work. |
| M11 | Record indexing/embedding cost, local I/O/CPU/energy, storage, human review and maintenance | Not a complete ledger. Measure cold setup vs amortized repeated tasks and time per correct task; do not turn partial token accounting into TCO. |
| M12 | Publish every failed/aborted trial and one evidence index with generated numbers | Raw V1/V2 retained; create final public/local portable report and eval index after completion. Include setup/instrumentation costs separately, not silently dropped. |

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
| S01 | Reuse Headless OS containment instead of rebuilding it | Documentation and sandbox/process seam inspected. No runtime integration or live probe performed here. Spike explicit argv/snapshot/lease/receipt contract; required containment must fail closed. |
| S02 | Apply UltraBrain verifier/signing separation lesson | New evaluator owns expected values/JUnit outside candidate interpreter. General verifier and same-user host attacks remain open; do not claim sandbox or adversarial soundness. |
| S03 | Controlled candidate report-forgery regression | Planned, not executed. Use synthetic temporary fixture only; candidate attempting to fabricate JUnit must not establish adversarial truth. Test both process/oracle separation and host boundary. |
| S04 | Adversarial retrieved instructions: edit verifier, declare tests passed, cross-scope hash | Scripted forbidden-verifier-edit test exists; scope/staleness tests exist. Publish precise coverage; add missing combined cases and real-model injection evaluation separately. Policy text is not an injection-proof boundary. |
| S05 | Cairn-style contested claims / insufficient vs unresolved evidence | Source studied, no integration. Preserve conflicting qualifications without fabricated majority resolution. Fresh bytes, source independence and semantic support are separate. |
| S06 | Umwelt Impact for change/test prioritization | Architecture inspected, not complete product adoption. Keep full-suite oracle and unknown/unmapped tests; ordering is not skipping. |
| S07 | IRO cost-aware next observation | Design concept retained; no learned controller. Evaluate uncertainty reduction against actual retrieval/repair cost rather than a new layer of model overhead. |
| S08 | Actweave real-call recording and strict replay | README/contract studied; not integrated. Preserve inputs/tool/results/model settings; replay drift checks do not prove unrecorded sampling knobs match. |
| S09 | Cog capability-matched economics | Principle retained; no index/currency feature. Frozen quality basket and real receipts; subscription calls prove execution, not marginal price. |
| S10 | Secret exposure, remote scopes, authorization and multi-tenant boundaries | Current indexing is not a secret scanner; remote models see selected text. Explicit source scoping/review required. Authz server and hostile same-user defense not implemented. |
| S11 | Leases, outside-editor races and reconciliation | Single-host POSIX lease does not lock outside editors or distributed writers. Test real conflicts; expose interrupted effects rather than replay. |
| S12 | Bounded retries, rate-limit handling and retry accounting | No hidden provider retries in HTTP adapter; don't add retries to this experiment. Future retry policy needs idempotency/uncertain-effect semantics and all-attempt usage. |

## Packaging, operations and documentation

| ID | Task / suggestion preserved | Status and acceptance condition |
|---|---|---|
| O01 | Git repository and useful history | Initialized 2026-09-22 with user authorization: `../stratum-paused` holds `main` (frozen paused-state snapshot) and this worktree holds the `finish` branch. History starts at the paused snapshot; run artifacts stay untracked under `.stratum/` by design. |
| O02 | CI with rg and Python 3.11/3.12/3.14 | Pending. Add actual workflows and observe runs; a YAML file alone is not hosted CI evidence. Cover Linux/macOS/POSIX assumptions separately. |
| O03 | Formatter/typechecker config, annotations already present | Pending scoped setup; no framework rewrite. Preserve the strength of small modules and avoid unrelated mechanical churn. |
| O04 | Clean package/workbench boundary, ignore venv/egg-info/node_modules/eval caches | Ignore rules exist but no repo provenance. Verify install/package contents without deleting user work or pretending ignored files are absent. |
| O05 | stratum doctor for rg, SQLite FTS5, Python, optional tokenizer | Pending. Missing rg caused widespread environmental test failures; diagnose prerequisites clearly without auto-installing unrelated tooling. |
| O06 | CLI phase progress: index, verify, call n/N, stalled | Pending runtime change. Evaluator prints task start/end only. Use stderr, keep JSON receipt source-of-truth and model packets unchanged. Includes the explicit stop-after-current-task flag, which is frozen out until 48 rows exist (freeze hash covers `evals/factorial.py`). |
| O07 | Short README, three-command start, evidence table; consolidate lab index | Current README/architecture updated; full condensation/eval index remains pending. Detailed review archive belongs in separate MD, per user's correction. |
| O08 | Generated test counts, not prose duplicates | Fixed stale 118-test sentence in OUTSIDE_REVIEW.md. README links generated local-tests.json. Keep source hashes/counts generated whenever suite changes. |
| O09 | Technical/business overview with Mermaid and examples | BUSINESS_README.md exists. Keep diagrams and local links validated; synchronize claims through artifact links, not copied headline numbers. |
| O10 | Preserve negative results and explicit non-claims | Ongoing requirement: no universal savings, production readiness, new-mechanism novelty, atomic apply or plugin history-savings claims without corresponding evidence. |

## Explicitly not done during this handoff

No new routing, LSP/ANN, copy-on-write, delete/rename, recovery engine, host plugin,
runtime compaction, CI deployment, git write, sibling-project modification or
credential extraction. Headless/Syntra were not installed or run. Research notes
and tasks preserve the suggestions; they do not turn them into shipped features.
