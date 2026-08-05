# Multi-Agent Architecture — Olist Dispute Resolution

## 1. Runtime topology

The system uses LangGraph `1.2.9` as a deterministic orchestration layer. Six
domain agents use the same hardcoded `gpt-4o-mini-2024-07-18` model through
Pydantic Structured Outputs. Data joins and arithmetic remain deterministic;
the model receives verified facts and returns a concise, auditable rationale.

```mermaid
flowchart TD
    S([START]) --> I[Coordinator Intake]
    I --> R[Coordinator Router Agent]
    R --> C[Customer Agent]
    R --> O[Order Agent]
    R --> P[Payment Agent]
    R --> D[Delivery Agent]
    R --> Y[Policy Agent]
    R --> A[Coordinator Assemble]
    R --> V[Verifier Agent]
    C --> R
    O --> R
    P --> R
    D --> R
    Y --> R
    A --> R
    V --> R
    R --> F[Coordinator Finalize]
    R --> X[Coordinator Fail]
    F --> E([END])
```

`Coordinator Router Agent` is an LLM agent. It receives a structured state
snapshot and returns one `next_node` in `RoutingDecision`; LangGraph executes
that decision through `Command(goto=...)`. It—not a Python `if/else` chain—
decides which domain agent runs next, when Policy has sufficient handoffs, and
whether verification proceeds to completion, repair, or failure.

## 2. Ownership and access

| Owner | Modules | Data access | Output |
| --- | --- | --- | --- |
| Member 1 | Coordinator Router Agent, graph, contracts, model factory, repository, trace, metadata, batch/release | Defines and injects read-only repository | Compiled graph, batch runner, output ZIP |
| Member 2 | Customer Agent, Order Agent | Customer/order/item/product/seller queries | `CustomerHandoff`, `OrderHandoff` |
| Member 3 | Payment Agent, Policy Agent | Payment and deterministic financial queries | `PaymentHandoff`, `PolicyHandoff` |
| Member 4 | Delivery Agent, Verifier Agent | Delivery queries and read-only cross-checks | `DeliveryHandoff`, `VerificationHandoff` |

Agents receive an `AgentExecutionContext`; the repository, model runner and
trace writer are runtime dependencies and are never serialized into graph
state. API credentials are loaded from `.env` only by the model factory.

## 3. State and handoff protocol

The graph state contains:

```text
run_id, case,
customer_handoff, order_handoff, payment_handoff, delivery_handoff,
policy_handoff, draft_output, verification_handoff,
routing_handoff, route_history, errors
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
- A rejected result returns to the Router Agent, which selects repair or
  `coordinator_fail`; this is not a hardcoded Python routing branch.
- Output persistence is intentionally outside the Coordinator and belongs to
  Member 1's batch runner; it writes a file only after `ainvoke_case` returns.
