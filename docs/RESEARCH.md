# Research record — 2026-09-21

## What the public evidence supports

- [Lost in the Middle](https://arxiv.org/abs/2307.03172): retrieval performance
  depends on the position of relevant information. Its specific experiments do
  not establish a fixed degradation rate for every current model.
- [MemGPT](https://arxiv.org/abs/2310.08560): explicit movement between memory
  tiers is established prior art. External memory is useful but still needs a
  policy deciding what enters the model window.
- [LLMLingua-2](https://arxiv.org/abs/2403.12968): trained extractive compression
  reduces prompt size. Compression quality and inference overhead must be included
  in comparisons; grammatical source preservation is valuable for code evidence.
- [LongMemEval](https://arxiv.org/abs/2410.10813): memory evaluation includes
  extraction, multi-session reasoning, temporal reasoning, updates and abstention.
  A system remembering a fact but ignoring its correction fails the real task.
- [ACE](https://arxiv.org/abs/2510.04618): structured incremental playbooks address
  information erosion during repeated rewriting. Unchecked accumulation creates
  another relevance problem; our decisions retain dependencies and validity.
- [Recursive Language Models](https://arxiv.org/abs/2512.24601), revision 3:
  prompts can be treated as an external environment inspected programmatically.
  Results are benchmark-specific; recursive model calls must be counted as costs.
- [Anthropic context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents):
  selective retrieval, compaction and structured memory serve different purposes.
- [Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp):
  filter intermediate data and compose tool operations in code before model input.
- [Jev introduction](https://docs.typesafe.ai/introduction) and
  [quickstart](https://docs.typesafe.ai/introduction/quickstart): typed Choice,
  Score and Noul requests operate on a supplied state; this is remote inference.
  [Confidence documentation](https://docs.typesafe.ai/confidence) states that
  confidence is derived from the answer distribution and thresholds need testing.
  We have not measured Jev, latency, calibration or price on these tasks.
  The [Jev adoption assessment](JEV.md) records current primary-source findings,
  cost arithmetic, safety boundaries and the decision to defer live routing.
- [DeepSeek chat completion API](https://api-docs.deepseek.com/api/create-chat-completion/):
  documents JSON response mode, output limits and cache usage fields. The initial
  HTTP adapter targets that contract, rejects abnormal completion and performs
  one attempt with no automatic retry. Local HTTP tests are not a live API test.
- [FastEmbed maintained source](https://github.com/qdrant/fastembed): provides local
  passage/query embeddings. The optional backend uses version 0.8.0 and BGE-small,
  verifies model artifact identity and counts local inference separately. Vector
  similarity is neither a verified call graph nor a calibrated answer confidence.

The new contribution being tested is the integration of local query execution,
versioned evidence, per-decision context compilation and executable workflows.
None of retrieval, context tiering, batching or classifiers is claimed as a new
invention. "Next frontier" is the user's ambition, not an established result.

## Source-level findings

Paths below are relative to `ds` unless they start with `../`.

| Source | Evidence inspected | Implication |
|---|---|---|
| Pi `7f06f9c` | `pi/packages/agent/src/agent-loop.ts`, `streamAssistantResponse` | `transformContext` precedes `convertToLlm`: a usable request-compilation seam. |
| Pi | `pi/packages/coding-agent/src/core/compaction/compaction.ts` | Summaries and recent history remain model context; compaction itself has model usage. |
| Oh My Pi `97f945c` | `oh-my-pi/packages/coding-agent/src/tools/read-summary.ts` | Tree-sitter summaries already use content-hashed per-session memoization; do not pretend all tools return naive full files. |
| DeepSeek Harness `ddefc45` | `deepseek-harness/packages/compaction/compaction-basic/README.md` | Pressure-driven condensation costs a model call and cannot shrink all prompt regions. Deterministic pruning is already present. |
| DeepSeek Harness | `deepseek-harness/packages/workflow/workflow/README.md` | Workflow engine/provider seams, deterministic scripts and explicit child failures already exist. |
| Reporecall | `../idea/src/search/evidence-compressor.ts`, `context-assembler.ts`, `README.md` | `../idea` is the actual Reporecall checkout. Extractive retrieval and explicit freshness are reusable; published figures are context assembly, not end-to-end task savings. |
| Umwelt | `../umwelt/docs/adr/deterministic-agent-evidence-gate.md`, `README.md` | Immutable observed state and verification receipts matter. Its failed B5 experiment cannot be relabeled a success; research materials and protected datasets remain untouched. |
| ContextRelay | `../agenttalk/contextrelay/src/usage-control.ts` | Summary/recent/raw caps reduce payloads; character truncation alone cannot guarantee semantic completeness. |
| ThinkTank | `../thinktank/concepts/iro/new-llm-loop/DESIGN.md` | External belief state and verified transitions have already been explored; no need to claim novelty for those primitives. |
| ThinkTank | `../thinktank/concepts/actweave/README.md` | Actweave moved to `../actweave`; model-boundary trace replay is useful evaluation precedent. |
| Refinery | `../refinery/.claude/workflows/implement-batch-plus.js` | Freeze tests, bind verdicts to head, parse CI mechanically, cap repair loops. |
| PFS | `../pfs/.claude/workflows/implement-batch-plus.js` | Explicit deadlines and resource handover prevent stalled stages blocking all work. |
| Borderly | `../borderly-customs-insights/.claude/workflows/implement-batch.js` | Correct path is plural `insights`. Dependency scheduling and stage results live in code; independent role contexts avoid giant shared transcripts. |

## Failure taxonomy

1. Repeated payload: a stateless request replays old context. Prefix caching can
   reduce processing/billing, but does not delete input from the attention window.
2. Control overhead: model calls decide the next mechanical search/read/poll.
   Local query programs and schedulers remove these decisions from the model path.
3. Low-value result volume: directories, boilerplate, generated files and logs
   displace evidence. Selective extraction must keep resolvable originals.
4. Stale beliefs: correct historical observations become wrong after a change.
   Content-version dependencies allow mechanical invalidation.
5. Lossy summary drift: repeatedly rewriting summaries loses qualifications.
   Preserve typed decisions and observations individually, with evidence links.
6. Coordination amplification: each subagent imports context and repeats work.
   Pass task-scoped packets and shared artifact handles; meter every worker.
7. False economy: saving tokens makes a wrong answer cheaper. Score success and
   recovery alongside cost, and refuse to infer quality from retrieval alone.
