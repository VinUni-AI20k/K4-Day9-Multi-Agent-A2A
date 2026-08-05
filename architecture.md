# System Architecture — Multi-Agent E-commerce Dispute Resolution

**Cohort** K4 · **Policy** `EC_POLICY_V2` · **Repo** `K4-3HQN-Multi-Agent-A2A`

Seven agents investigate 50 Olist customer disputes. A coordinator dispatches
four specialists that read disjoint slices of the data, a policy engine turns
their findings into a decision, and an independently written verifier re-derives
the numbers from source before anything is written.

---

## 1. Execution flow

```mermaid
graph TD
    IN[input/EC_XXX.json] --> CO[Coordinator Agent]
    CO --> DS[(DataStore<br/>indexed CSV join)]
    DS --> BUNDLE[OrderBundle]

    BUNDLE --> CU[Customer Agent]
    BUNDLE --> OP[Order &amp; Product Agent]
    BUNDLE --> PA[Payment Agent]
    BUNDLE --> DE[Delivery Agent]

    CU -->|Handoff| PO[Policy Agent]
    OP -->|Handoff| PO
    PA -->|Handoff| PO
    DE -->|Handoff| PO

    PO -.->|round 2: clarification request| DE
    PO -.->|round 2: clarification request| PA
    PO -.->|round 2: clarification request| OP
    DE -.->|answer| PO
    PA -.->|answer| PO
    OP -.->|answer| PO

    PO -->|PolicyDecision| VE[Verifier Agent]
    VE -->|fail, round &lt; 2| VE
    VE -->|pass| OUT[output/EC_XXX.json]
    VE --> TR[logging/trace.jsonl]
```

The four specialists run concurrently in one superstep; they touch disjoint
slices of the bundle and never each other's state. LangGraph drives the graph
when installed, otherwise an equivalent executor with the same node names and
state contract runs — the topology is identical either way.

---

## 2. Agent roles

| Agent | Owns | Produces | LLM role |
|---|---|---|---|
| **Coordinator** | ticket intake, fan-out, repair loop, file IO | `CaseOutput` | dispatch questions |
| **Customer** | shopper identity, purchase history | `CustomerContext` | reviewer |
| **Order & Product** | items, sellers, products, categories | `OrderFacts` | reviewer |
| **Payment** | payment rows vs items + freight | `PaymentReconciliation` | reviewer |
| **Delivery** | delivery timing, per-seller handoff | `DeliveryAnalysis` | reviewer |
| **Policy** | `EC_POLICY_V2` cascade, refund, actions, evidence | `PolicyDecision` | reviewer + negotiator |
| **Verifier** | gates G1–G11, independent recompute | error codes | semantic cross-check |

---

## 3. Data access matrix

Least privilege: an agent that cannot see a table cannot guess from it.

| Agent | `orders` | `customers` | `order_items` | `order_payments` | `products` | `sellers` | `category_translation` | `reviews` | `geolocation` |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| Coordinator | R | | | | | | | | |
| Customer | R | **R** | | | | | | | |
| Order & Product | R | | **R** | | **R** | R | R | | |
| Payment | R | | R | **R** | | | | | |
| Delivery | **R** | | R | | | | | | |
| Policy | — receives handoffs only, never reads CSV — | | | | | | | | |
| Verifier | R | R | R | R | R | R | | | |

`reviews` and `geolocation` are never loaded: no `EC_POLICY_V2` rule references
them, and skipping them removes ~74 MB of parse time.

---

## 4. Handoff contract

Every A2A message is a `Handoff` (`src/contracts.py`):

```python
ticket_id              # EC_XXX  (the case, never the order_id)
from_agent / to_agent  # closed vocabulary
question               # what this agent was asked
facts                  # one complete typed domain payload
evidence_ids           # source IDs this agent can prove
missing_or_conflicting # gaps and contradictions found
next_suggestion        # recommendation for the receiver
```

### Round two — negotiation

The policy agent does not accept the first-round facts blindly. Four
cross-domain tensions trigger a clarification request back to the owning agent,
and the answer is folded into the rationale before the decision is locked:

| Trigger | Asked of | Cases |
|---|---|---:|
| late delivery with no late seller | `delivery_agent` | 10 |
| terminal status carrying delivery timestamps | `delivery_agent` | 14 |
| split payment on a late order | `payment_agent` | 5 |
| paid order with no item rows | `order_product_agent` | 6 |

Observed on the latest real run: **342 handoffs across 50 cases, 46 of them
round-two replies**, including 11 dynamic re-checks caused by specialist review
conflicts in addition to the policy triggers above. The traffic is
bidirectional, and every message is reconstructable from `trace.jsonl`.

---

## 5. Where decisions are allowed to come from

```
TIER 1  COMPUTE    deterministic Python          -> every graded number
TIER 2  REVIEW     specialist prompt + tool facts -> explanation, conflicts, trace
TIER 3  NEGOTIATE  policy <-> specialist, round 2-> rationale, trace
TIER 4  VERIFY     gates + independent recompute -> pass / fail / repair
```

The reviewer channel is deliberately powerless over submitted values. It may
append advisory observations to `missing_or_conflicting`; it cannot change
confidence, issue codes, refund, actions, IDs, timestamps or totals. Development
runs may use an offline fallback. Official runs use `--require-remote`, which
fails closed if a model call or response contract fails, so the trace cannot
silently pretend that a rule fallback was a remote agent.

---

## 6. Policy cascade (`src/policy/rules.py`)

Pure function, no I/O, no model call. First match wins.

| # | `primary_issue` | Condition | Responsible | Refund |
|:-:|---|---|---|---|
| 1 | `canceled_order_paid` | status canceled ∧ Σpay > 0 | `platform` / `OLIST_PLATFORM` | Σ payment |
| 2 | `unavailable_order_paid` | status unavailable ∧ Σpay > 0 | `platform` / `OLIST_PLATFORM` | Σ payment |
| 3 | `late_delivery_seller` | late ∧ ∃ seller past `shipping_limit_date` | `seller` / each offender | Σ freight |
| 4 | `late_delivery_logistics` | late ∧ no seller late | `logistics_provider` / `LOGISTICS_PROVIDER` | Σ freight |
| 5 | `valid_split_payment` | ≥2 payment rows ∧ reconciled | — | 0 |
| 6 | `unsupported_late_claim` | fallback | — | 0 |

Lateness is strict (`> 0`): a variance of exactly zero is on time. Secondary
issues and resolution actions follow fixed orders defined in the same module.

---

## 7. Verifier gates

| Gate | Check |
|---|---|
| G1 | Pydantic `CaseOutput` schema |
| G2 | closed vocabularies |
| G3 | array limits (5/5/3/5/5/5/5/3/3/20/5) |
| G4 | every evidence ID re-looked-up in the CSV |
| G5 | evidence ID format |
| G6 | all money and hours rounded to 2 decimals |
| G7 | null matrix for orders with no item row |
| G8 | status ⟺ refund, refund matches the policy table, no history in `affected_entities`, party matches issue |
| G9 | secondary / action ordering, rank sequence, timestamp format |
| G10 | **independent recompute** of payment, freight, item totals and delivery variance straight from source rows |
| G11 | every handoff carries the case ID, not the order ID |

Failures return owner-tagged codes (`G7_NULL_MISMATCH_RECONCILED`,
`G3_ARRAY_LIMIT_ITEM`, …) so a failing case routes to the seat that owns it.
Repair is mechanical only — arrays are truncated, decisions are never rewritten.

`tools/validate_output.py` re-runs the equivalent checks without importing
`src/agents`, as a genuine second opinion, and additionally asserts the expected
issue distribution.

---

## 8. Repository layout

```
src/
  contracts.py     frozen Pydantic boundary shared by every component
  config.py        model declaration, policy flags, array limits
  datastore.py     indexed CSV join -> OrderBundle
  llm.py           prompt-aware coordinator/reviewer client + fail-closed mode
  trace.py         thread-safe JSONL writer
  graph.py         coordinator, fan-out, output assembly, repair
  main.py          CLI
  agents/          base, customer, order_product, payment, delivery, policy, verifier
  policy/          rules.py (pure cascade) + EC_POLICY_V2.md
prompts/           shared evidence context + one capability prompt per agent
tests/             factory.py + 106 tests (unit, gates, 50-case end to end)
tools/             validate_output.py, package.py
logging/           trace.jsonl, metadata.json
```

---

## 9. Reproducing a run

```bash
pip install -r requirements.txt
python -m src.main --all --workers 4 --require-remote  # official agent run
python tools/validate_output.py --strict  # independent re-check
python tools/package.py                   # submission.zip, output/ only
pytest tests/ -q                          # 106 tests
```

Determinism: `temperature=0`, `seed=42`, no wall-clock or random input in any
computed value, so repeated runs produce byte-identical output files.
