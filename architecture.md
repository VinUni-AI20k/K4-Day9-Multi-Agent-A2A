# Multi-Agent Architecture — Olist Dispute Resolution

## 1. Runtime topology

The system uses LangGraph `1.2.9` as a deterministic orchestration layer. Six
domain agents use the same hardcoded `gpt-4o-mini-2024-07-18` model through
Pydantic Structured Outputs. Data joins and arithmetic remain deterministic;
the model receives verified facts and returns a concise, auditable rationale.

```mermaid
flowchart TD
    S([START]) --> I[Coordinator Intake]
    I --> C[Customer Agent]
    I --> O[Order Agent]
    I --> P[Payment Agent]
    I --> D[Delivery Agent]
    C --> J[Policy Agent]
    O --> J
    P --> J
    D --> J
    J --> A[Coordinator Assemble]
    A --> V[Verifier Agent]
    V --> F[Coordinator Finalize]
    F --> E([END])
```

The four data-domain nodes execute in parallel and write separate keys in
`InvestigationState`. Policy is a fan-in barrier: it cannot run until all four
handoffs are present. The Verifier is a hard gate; rejected drafts are never
returned as valid outputs.

## 2. Ownership and access

| Owner | Modules | Data access | Output |
| --- | --- | --- | --- |
| Member 1 | Coordinator, graph, contracts, model factory, repository interface, trace, metadata | Defines and injects read-only repository | Compiled graph and platform APIs |
| Member 2 | Customer Agent, Order Agent | Customer/order/item/product/seller queries | `CustomerHandoff`, `OrderHandoff` |
| Member 3 | Payment Agent, Policy Agent | Payment and deterministic financial queries | `PaymentHandoff`, `PolicyHandoff` |
| Member 4 | Delivery Agent, Verifier Agent, batch/release | Delivery queries and read-only cross-checks | `DeliveryHandoff`, `VerificationHandoff` |

Agents receive an `AgentExecutionContext`; the repository, model runner and
trace writer are runtime dependencies and are never serialized into graph
state. API credentials are loaded from `.env` only by the model factory.

## 3. State and handoff protocol

The graph state contains:

```text
run_id, case,
customer_handoff, order_handoff, payment_handoff, delivery_handoff,
policy_handoff, draft_output, verification_handoff, errors
```

Every handoff uses protocol version `1.0`, forbids unknown fields, and includes
the run/case identity, producer, consumer, model, verified facts, evidence,
short rationale, warnings, timestamps and token/latency usage. The Coordinator
rejects a handoff if its `run_id`, `case_id`, or `from_agent` does not match the
active execution.

The public platform API is:

```python
build_graph(services: RuntimeServices) -> CompiledStateGraph
await Coordinator(services).ainvoke_case(case_json) -> CaseOutput
```

The shared `OlistDataRepository` is the sole CSV access layer. It indexes the
customer, order, item, payment, product, seller and category-translation files
once and exposes four domain methods: `get_customer_context`,
`get_order_context`, `get_payment_context`, and `get_delivery_context`. Those
methods preserve source order, calculate BRL using `Decimal`, and never expose a
mutable data structure to an agent.

## 4. Observability

`JsonlTraceWriter.start_run()` truncates `logging/trace.jsonl` before the latest
50-case run. The trace records run/case lifecycle, agent starts, filtered tool
facts, structured responses, handoffs, validation results, latency and token
usage. Secret-like keys are redacted. Raw hidden chain-of-thought is not stored.

`logging/metadata.json` is generated after the run and records:

- model snapshot: `gpt-4o-mini-2024-07-18`;
- parameter size: `not_publicly_disclosed`;
- approval: `instructor_approved`;
- actual Python/OS, LangGraph version, run ID, duration and case count.

## 5. Failure behavior

- Invalid input or policy version fails before agent execution.
- The OpenAI client retries transient/structured-output failures at most twice.
- Agent exceptions and invalid handoffs terminate that case and emit
  `case_failed`.
- A failed Verifier emits `validation_result` followed by `case_failed`.
- Output persistence is intentionally outside the Coordinator and belongs to
  the batch runner; it writes a file only after `ainvoke_case` returns.
