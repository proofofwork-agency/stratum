# Standalone product gate

> **Correction notice (2026-09-23, coordinator audit).** Several headline numbers in this
> document were re-checked against raw per-call data in the
> [claims integrity audit](audits/2026-09-23-claims-integrity/REPORT.md). The binding caveats are:
> - The "v19b 8/8, −60.75%" structural result is **7/8 without answer-key feedback**, and uncached input+output rose 63.2%.
> - The "v19b 5-turn −72.39%" run used the **v16** wheel with an answer-key verifier that the baseline lacked; uncached input+output rose 42.9%.
> - The 95.92% / 65.12% census is **69% steelseed-derived** and is withdrawn as a representative workload statistic.
> - The virtualize V2 (−63.31%) and two-edit (−51.66%) results are best-case synthetic fixtures (filler files plus kept declarations).
> - "48/48" Sol rows means rows completed; 25/48 tasks succeeded.
>
> No result here supports a global or heavy-coding reduction claim. New claims come only from
> the multi-language held-out Heavy Coding Gate v1 (`docs/proposals/heavy-coding-gate-v1-draft.md`).

This gate applies to the installed standalone product before the Oh My Pi plugin
comparison. The supported `stratum fix` path uses the parent-owned Docker oracle
for JSON-callable Python functions. `stratum code` also accepts parent-owned
Docker command cases for other languages. The lower-level
Python `CodingRun` API remains an experimental operator API with arbitrary verifier
argv and must not be treated as an adversarial verdict boundary.

| Requirement | Current evidence | Exit condition |
|---|---|---|
| Frozen four-arm study | [Sol audit](audits/2026-09-23-factorial-sol-final.json) validates 48/48 rows, complete reported usage and frozen source hashes before product changes. The earlier Astra V2 study remains separate and incomplete. All Sol failures and abstentions are included; no experimental edit format meets the default gate. | Complete. Do not pool different models or revise an observed fixture. |
| Parent-owned verdict and OS boundary | Historical [forgery](audits/2026-09-22-verifier-forgery.json) and [adapter shadow](audits/2026-09-23-adapter-shadow.json) attacks show the old path was unsafe. Current `stratum fix`/`code` require an external catalog or command plan, Docker mount preflight and a trusted verifier; adapter cwd is outside candidate source. All six wheel smokes exercise the installed default command with a correct candidate, scripted repair, exact forged source and candidate adapter shadow. Every forgery is rejected and no host marker is written. The [installed TypeScript model smoke](audits/2026-09-23-guarded-wheel-v4-ts-model-smoke.json) passed three external Docker command cases. | Complete for JSON-callable Python functions and operator-supplied command cases. The lower-level operator API retains its explicit unsafe-verifier boundary. |
| Install and platform matrix | Current guarded-agent v19b wheel SHA-256 `8e97341efa39f3e7c1c6944cdebdc775c626877f5f615b9b16713d43aa95b82f` contains 36 code files byte-identical to source. The [current six-platform matrix](audits/2026-09-23-guarded-v19b-matrix-summary.json) passed 1,224/1,224 Python tests with zero skips, six clean wheel smokes on macOS and Linux Python 3.11, 3.12 and 3.14, plus three Bun duplicate-operation tests. An [installed-wheel TypeScript smoke](audits/2026-09-23-guarded-v19b-installed-exact-smoke.json) confirmed zero-model exact editing and real GLM fallback when extra requirements are present. The [ten-turn exact-edit session](audits/2026-09-23-omp-v19-persistent-exact-summary.json) passed 10/10 in both arms; Stratum used zero model tokens and 12.4 seconds versus OMP's 197,047 tokens and 157.2 seconds. Its exact-snippet scope is narrow and must not be called a global saving. The earlier [v16 gate](audits/2026-09-23-guarded-v16-matrix-summary.json) and [LSP holdout](audits/2026-09-23-omp-v16-lsp-refresh-holdout-results.json) remain evidence for the still-included large-file route. | Local release gate complete for this wheel. Hosted CI and global workload proof remain separate. |
| Documentation and limits | [Coding guide](CODING_HARNESS.md), [architecture](ARCHITECTURE.md), [task register](TASKS.md) and [examples](../examples) describe the current trust boundary. | Keep provider billing, hosted CI and operator case coverage limits explicit. |

The original standalone local gate passed before the Oh My Pi plugin run.
The subsequent source-prefetch and direct OMP adapter wheel passed a six-platform
matrix at SHA-256
`767d65416a8b8c784a12a0f459d63efaf8210a345c4acadfb0f49b0f25afab6e`.
The current guarded-agent wheel has its own six-platform matrix above; the
earlier matrices remain historical evidence for their earlier packages. The
privacy-preserving [local prompt census](audits/2026-09-23-omp-exact-prompt-census.json)
found no strict exact-edit prompts in 2,510 historical project user turns, so
the new deterministic path cannot support a global saving claim for that
sample. The
earlier v13e wheel also passed a [fresh paired two-file OMP utility holdout](audits/2026-09-23-omp-v13e-multifile-utils-results.json)
with 58.3% fewer logical tokens and 71.1% longer wall time. Both arms passed
public and hidden tests. This is one task, so the global goal and speed target
remain open. The
earlier clean installed-wheel TypeScript run used 3,217 OMP-reported tokens,
three root-bound tool calls and four provider turns. The original remained
unchanged until the parent-owned Docker command cases passed and
`apply-candidate` promoted one file. The v6 external holdout used the
installed wheel and the same parent-owned Docker boundary, but graded its
candidate files without promoting them. Its 79.1% token saving is specific to
single-file edit precision; the global 50–60% goal remains unproven.
Failed preliminary matrix setups and the bind-mounted filesystem lease limit
for the earlier wheel are recorded in the
[setup audit](audits/2026-09-23-current-suite-setup-attempts.json).

Its
on/off comparison needs the same frozen tasks, model/settings and acceptance
checks, with paired correct outcomes, all provider input/output, tool rounds,
wall time and recovery work. OMP 18.2.9's native loader passes with the corrected
signal argument. The exact `gpt-6-sol` model remained unavailable through the
OMP ChatGPT endpoint; the user later authorized an Astra-default paired run.
The initial corrected comparison used `--no-tools`, disabling OMP's compact
tool mounting and inflating the plugin prompt. The subsequent
[five-pair compact-tool comparison](OMP_PLUGIN_EVAL.md#compact-tool-paired-result)
found 5/5 correct answers in both arms. Stratum used 28.4% fewer reported
tokens, with estimated cost 18.1% lower and summed wall time 28.2% lower.
These are small authored source questions, not a general production guarantee.
The earlier broken-adapter and disabled-mount runs remain separate evidence.
