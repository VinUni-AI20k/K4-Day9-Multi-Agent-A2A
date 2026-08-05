# Agent Integration Contract

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
```

Only `OPENAI_API_KEY` belongs in `.env`. Do not put the model name there; it is
hardcoded in `src/dispute_resolution/config.py` for grading.

## Files owned by each branch

Create implementations under `src/dispute_resolution/implementations/`:

```text
Member 2: customer_agent.py, order_agent.py
Member 3: payment_agent.py, policy_agent.py
Member 4: delivery_agent.py, verifier_agent.py, batch_runner.py
```

Do not edit `state.py`, `schemas/handoffs.py`, or `agents/protocols.py` on a
domain-agent branch. Request a platform contract change instead, so all agents
remain compatible.

## Required agent pattern

Each agent must:

1. Query only the relevant read-only repository method.
2. Call `context.trace_tool_result(...)` with filtered facts.
3. Call `context.model_runner.ainvoke(AgentCommentary, ...)` exactly once using
   the deterministic facts as input.
4. Return its exact handoff class with the active run/case IDs.
5. Put only a concise explanation in `rationale_summary`; never request or log
   hidden chain-of-thought.

The model returns only `rationale_summary` and `warnings`. It may interpret
verified facts, but must not calculate money/timestamps or invent evidence.
Handoff `facts` must be the unchanged object returned by deterministic tools.

Every domain handoff now returns to `coordinator_router`, not directly to Policy.
The Router Agent is owned by Member 1 and calls the model to choose the next
node from the accumulated state. Do not add `if/else` routing or direct graph
edges inside a domain agent.

Use `dispute_resolution.implementations.support.request_commentary` to avoid
duplicating the model call. A Customer Agent, for example, only needs to fetch
`context.repository.get_customer_context(order_id)`, trace that tool result,
request commentary, then build `CustomerHandoff` from those same facts.

## Repository methods now available

`OlistDataRepository("data")` implements the platform interface and loads CSV
indexes once per process:

```text
get_customer_context(order_id) -> CustomerFacts
get_order_context(order_id)    -> OrderFacts
get_payment_context(order_id)  -> PaymentFacts
get_delivery_context(order_id) -> DeliveryFacts
```

The methods preserve CSV source order, use `Decimal` internally for BRL, round
money/hours to two decimals, and return `null` reconciliation fields for orders
without items. Category names remain the original Olist Portuguese values.

## Batch-runner boundary

The release runner should:

1. Create one `run_id` and call `trace.start_run(run_id)` once.
2. Construct the repository, model runner, six agents and `RuntimeServices`.
   Also inject `LLMRouterAgent()` as `router_agent`.
3. Pass each parsed input dictionary to `Coordinator.ainvoke_case`.
4. Persist an output JSON only after the call succeeds.
5. Finish the trace and write metadata after all 50 cases.
6. Validate that `output/` contains exactly `EC_001.json` through `EC_050.json`
   before creating the submission ZIP.
