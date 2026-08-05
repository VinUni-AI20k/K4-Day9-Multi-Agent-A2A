# Multi-agent improvement audit — score 79.4181

## 1. Score diagnosis

The submitted score image reports:

| Rubric block | Score |
|---|---:|
| Case assessment | 80.4544 |
| Affected entities | 80.7971 |
| Customer/product context | 79.9862 |
| Delivery | 78.4033 |
| Payment reconciliation | 80.1740 |
| Root cause/evidence | 79.2695 |
| Resolution actions | 75.5542 |
| **Overall** | **79.4181** |

The first six blocks cluster near 80, while resolution actions are about four
points lower. Historical identical submissions varied by roughly 0.3 overall
and up to 2.8 inside one block, so a change below several cases is not reliable
evidence of improvement.

The grader receives only `output/`, so prompt/trace improvements cannot raise
the numerical score unless they change submitted JSON. Prompts still matter for
the required multi-agent evidence, but output hypotheses must be isolated and
tested separately.

## 2. What was rule-based or canned

| Previous location | Previous behaviour | Decision |
|---|---|---|
| `src/graph.py::QUESTIONS` | Four fixed specialist questions; `coordinator.md` was unused | Remote coordinator now reads a detailed capability map; fixed questions remain only as development fallback |
| `prompts/*.md` | Most files were never loaded | `LLMClient` now composes shared and specialist system prompts at runtime |
| `BaseAgent.suggestion/clarify` | Canned handoff and round-two text | Remote `note` now supplies the handoff conclusion; canned text is fallback only |
| `PolicyAgent` | Read `policy.md` but never sent it to the model | Policy prompt now runs the exact seven ordered checks and records `checks_run` |
| `VerifierAgent.llm` | Stored but never called | Verifier now performs a remote advisory semantic pass after G1-G11 |
| `offline_review()` | Silent if/else replacement for a failed model | Official `--require-remote` runs fail closed; offline logic is development/test only |
| `seller_two_causes=True` | Added a second cause to ten seller-late cases | Removed; one primary issue now has exactly one rank-1 cause |
| `--workers` | CLI option existed but cases still ran sequentially | Case-level concurrency is now implemented with stable result ordering |

## 3. Rules that must remain deterministic tools

The following are not harmful hard-coding. They are explicit task contracts and
must not be delegated to a small LLM:

- CSV joins and ID existence checks;
- monetary sums, two-decimal rounding and the 0.10 BRL tolerance;
- timestamp parsing and hour subtraction;
- primary-rule priority and closed enum vocabulary from `EC_POLICY_V2`;
- array limits, deduplication and source order;
- null matrix for orders without item rows;
- evidence-ID formatting and existence gates;
- exact Portuguese category values from `product_category_name`;
- schema validation and G1-G11 recomputation.

The full remote experiment proved this boundary is necessary. Before the prompt
was tightened, the model generated false arithmetic conflicts, interpreted
`delivered` as “cannot be late”, interpreted an empty late-seller list as
contradicting logistics responsibility and tried to rename closed enum values.
Agents should call and interpret these tools; they should not replace them.

## 4. Runtime agent design now implemented

1. Coordinator reads ticket, scope, datastore summary and a detailed specialist
   capability catalogue.
2. It emits four validated questions. Object/array “answers” from the model are
   rejected as invalid dispatches.
3. Four domain agents run concurrently. Each prompt lists ordered functions and
   returns `checks_run`, `conflicts` and an evidence-grounded note.
4. Policy receives typed handoffs, performs conditional round-two questions and
   reviews the deterministic policy proposal.
5. Verifier runs G1-G11 independently, then asks a separate model pass for an
   advisory semantic opinion.
6. `--require-remote` forbids offline fallback in an official trace.

Latest verified run:

- 50/50 cases passed;
- 396 remote model calls;
- 0 offline fallbacks;
- 342 A2A handoffs, including 11 model-triggered owner re-checks;
- 1,580 trace records;
- 642 trace events with `backend=remote` and token usage;
- 106/106 automated tests passed;
- independent validator passed all 50 outputs.

## 5. Portuguese category policy

`category_names` must remain the raw Portuguese source label. Do not use the
English translation table and do not create new broader groups because the
submission schema has no group field. The shared prompt explicitly preserves
labels such as `esporte_lazer`, `cama_mesa_banho`, `beleza_saude`,
`moveis_decoracao` and `informatica_acessorios`.

This is the strongest measured result in the submission history: translating
categories to English reduced the overall score from the high 70s to about 5.

## 6. Score-improvement strategy

### Safe submitted change

Remove the extra rank-2 carrier cause from the ten `late_delivery_seller`
cases. The README example and the calibrated finding both support one cause per
primary issue. Extra array entries risk false-positive hard gates.

### Highest-value unresolved block

`resolution_actions` remains the only stable underperformer. Test action
hypotheses as separate output variants; never let the model invent a new action
outside the allowed vocabulary.

Priority variants:

1. Current literal interpretation: seller-late gets
   `review_seller_handoff`; logistics-late gets `review_carrier_delay`.
2. Add `review_carrier_delay` to seller-late cases as a second review action.
3. Investigate the four one-action cases (`EC_001`, `EC_022`, `EC_025`,
   `EC_038`) only if an allowed additional action is supported by the brief.

Each experiment must change one rule only and record exact affected case IDs.
Because the grader is noisy, compare variants across at least two identical
resubmissions or require a change larger than the measured noise band.

### What not to do

- Do not let an LLM calculate money or hours.
- Do not translate Portuguese categories.
- Do not duplicate product IDs per item row.
- Do not output only responsible sellers in `affected_entities.seller_ids`.
- Do not allow reviewer conflicts to lower a contract-defined confidence value.
- Do not call a fallback trace “remote multi-agent”.

## 7. Remaining model limitation

The small reviewer still produces advisory false positives on some cases,
especially when visually summing item rows and in the broad Verifier pass.
These observations are retained in trace for transparency but cannot mutate the
submission. A future improvement should give each agent narrower function-level
tool attestations rather than asking one model call to re-read a large bundle.
This will improve trace quality; it is not expected to improve output score by
itself.

## 8. Model-size compliance risk

The current run declares `gpt-4o-mini` as 8B using a third-party estimate, but
OpenAI has not published that parameter count. The source assertion therefore
does not prove the lab's `<=10B` rule.

For a defensible final trace, use `Qwen/Qwen2.5-7B-Instruct` through a local or
OpenAI-compatible endpoint and regenerate all artifacts. Its official model
card states 7.61B parameters and specifically documents structured JSON plus
Vietnamese and Portuguese support:

- https://huggingface.co/Qwen/Qwen2.5-7B-Instruct

Do not change metadata alone. The model name, endpoint run, trace and metadata
must describe the same real execution.
