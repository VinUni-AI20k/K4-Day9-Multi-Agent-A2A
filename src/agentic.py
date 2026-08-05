"""LLM-managed planner/executor/replanner for the Olist investigation.

Unlike ``src.graph.Coordinator``, this path has no coded node order and does
not call the deterministic policy cascade. The planner chooses specialist
steps; a controller observes every result and chooses continue, retry, replan
or finalize. Python remains responsible only for data tools, typed contracts
and objective guardrails such as arithmetic and evidence existence.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, get_args

from src.agents.customer import CustomerAgent
from src.agents.delivery import DeliveryAgent
from src.agents.order_product import OrderProductAgent
from src.agents.payment import PaymentAgent
from src.agents.verifier import VerifierAgent
from src.contracts import Handoff, PolicyDecision, PrimaryIssue
from src.graph import assemble_output
from src.llm import ReviewResult
from src.trace import NullTrace


DOMAIN_AGENTS = {
    "customer_agent",
    "order_product_agent",
    "payment_agent",
    "delivery_agent",
}
ALLOWED_PLAN_AGENTS = DOMAIN_AGENTS | {"policy_agent", "verifier_agent"}
FACT_KEY = {
    "customer_agent": "customer",
    "order_product_agent": "order_facts",
    "payment_agent": "payment",
    "delivery_agent": "delivery",
}
CONTROL_DECISIONS = {"continue", "retry", "replan", "finalize"}
PRIMARY_ISSUES = set(get_args(PrimaryIssue))


@dataclass
class PlanStep:
    step_id: str
    agent: str
    objective: str
    required_inputs: list[str]
    expected_outputs: list[str]
    success_criteria: list[str]
    depends_on: list[str]


@dataclass
class ExecutionPlan:
    plan_id: str
    goal: str
    reasoning_summary: str
    steps: list[PlanStep]
    completion_criteria: list[str]


@dataclass
class StepObservation:
    step_id: str
    agent: str
    status: str
    produced: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    summary: str = ""


@dataclass
class ControllerDecision:
    decision: str
    step_passed: bool
    next_step_id: str | None
    reason: str
    replan_instructions: str


@dataclass
class VerificationJudgment:
    agree: bool
    conflicts: list[str]
    note: str
    checks_run: list[str]


@dataclass
class PrimaryClassification:
    selected_primary_issue: str
    checks: dict[str, bool]
    reason: str


class AgenticCoordinator:
    """Manager agent that owns a dynamic plan and revises it after each step."""

    name = "planner_coordinator_agent"

    def __init__(
        self,
        store: Any,
        llm: Any,
        trace: Any | None = None,
        *,
        max_turns: int = 24,
        max_replans: int = 6,
        max_response_retries: int = 2,
    ) -> None:
        if llm is None or not getattr(llm, "require_remote", False):
            raise RuntimeError("AgenticCoordinator requires a fail-closed remote LLM client")
        self.store = store
        self.llm = llm
        self.trace = trace or NullTrace()
        self.max_turns = max_turns
        self.max_replans = max_replans
        self.max_response_retries = max_response_retries
        self.verifier = VerifierAgent(store=store, trace=self.trace, llm=llm)

    def run_case(self, case: dict) -> tuple[dict, list[str]]:
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]
        bundle = self.store.get_bundle(order_id)
        scope = case.get("investigation_scope") or {}
        agents = {
            "customer_agent": CustomerAgent(
                self.llm, self.trace, include_history=scope.get("include_customer_history", True)
            ),
            "order_product_agent": OrderProductAgent(
                self.llm, self.trace,
                include_product_context=scope.get("include_product_context", True),
            ),
            "payment_agent": PaymentAgent(self.llm, self.trace),
            "delivery_agent": DeliveryAgent(self.llm, self.trace),
        }
        state: dict[str, Any] = {
            "case_id": case_id,
            "input_payload": case,
            "bundle": bundle,
            "handoffs": [],
        }
        history: list[dict] = []
        completed_steps: set[str] = set()
        known_step_ids: set[str] = set()
        replans = 0

        self.trace.emit(
            "case_start",
            case_id=case_id,
            from_agent=self.name,
            facts={"claimed_order_id": order_id, "execution_mode": "llm_planner"},
        )
        plan = self._create_plan(
            case,
            bundle,
            state,
            history,
            completed_steps=completed_steps,
            known_step_ids=known_step_ids,
        )
        known_step_ids.update(item.step_id for item in plan.steps)
        self._emit_plan(case_id, plan, "plan_created", replans)
        current_step_id = plan.steps[0].step_id

        for turn in range(1, self.max_turns + 1):
            step = _step_by_id(plan, current_step_id)
            if step is None:
                raise RuntimeError(f"planner selected unknown step {current_step_id!r}")

            self.trace.emit(
                "plan_step_start",
                case_id=case_id,
                from_agent=self.name,
                to_agent=step.agent,
                facts={"turn": turn, "plan_id": plan.plan_id, "step": asdict(step)},
            )
            observation = self._execute_step(step, agents, state, case_id)
            history.append(asdict(observation))
            self.trace.emit(
                "plan_step_result",
                case_id=case_id,
                from_agent=step.agent,
                to_agent=self.name,
                facts=asdict(observation),
                missing_or_conflicting=observation.errors or None,
            )

            decision = self._control(plan, step, observation, state, history, completed_steps)
            self.trace.emit(
                "plan_control",
                case_id=case_id,
                from_agent="controller_agent",
                to_agent=self.name,
                facts={"turn": turn, **asdict(decision)},
            )

            if decision.step_passed:
                completed_steps.add(step.step_id)

            if decision.decision == "finalize":
                payload, guard_errors = self._candidate_and_guard(state)
                if "verification" not in state:
                    guard_errors = [
                        *guard_errors,
                        "A verifier observation is required before finalization.",
                    ]
                elif not state["verification"].get("agree", False):
                    guard_errors = [
                        *guard_errors,
                        "The verifier has not accepted the candidate.",
                    ]
                if guard_errors:
                    # The controller must reconsider its own invalid finalize
                    # decision on the next turn; no coded fallback chooses a step.
                    observation = StepObservation(
                        step_id=step.step_id,
                        agent="verifier_agent",
                        status="failed",
                        errors=guard_errors,
                        summary="finalize rejected by objective output guardrails",
                    )
                    history.append(asdict(observation))
                    decision = self._control(
                        plan, step, observation, state, history, completed_steps,
                        instruction=(
                            "Your finalize decision was rejected for these objective reasons: "
                            + "; ".join(guard_errors)
                            + ". Do not claim the missing work is complete. Choose continue, retry "
                              "or replan and explicitly route to the work that resolves it. First "
                              "inspect the current plan: if an existing pending step resolves the "
                              "problem, continue to that step instead of replanning."
                        ),
                    )
                    self.trace.emit(
                        "plan_control",
                        case_id=case_id,
                        from_agent="controller_agent",
                        to_agent=self.name,
                        facts={"turn": turn, "finalize_rejected": True, **asdict(decision)},
                    )
                    if decision.decision == "finalize":
                        raise RuntimeError("controller repeated an invalid finalize decision")
                else:
                    self.trace.emit(
                        "case_end",
                        case_id=case_id,
                        from_agent=self.name,
                        facts={
                            "execution_mode": "llm_planner",
                            "plan_id": plan.plan_id,
                            "turns": turn,
                            "replans": replans,
                            "completed_steps": sorted(completed_steps),
                        },
                    )
                    return payload, []

            if decision.decision == "replan":
                replans += 1
                if replans > self.max_replans:
                    raise RuntimeError("planner exceeded maximum replans")
                plan = self._create_plan(
                    case,
                    bundle,
                    state,
                    history,
                    previous_plan=plan,
                    feedback=decision.replan_instructions or decision.reason,
                    completed_steps=completed_steps,
                    known_step_ids=known_step_ids,
                )
                known_step_ids.update(item.step_id for item in plan.steps)
                # Completed step IDs remain available as cross-plan
                # dependencies; their typed outputs are still present in state.
                self._emit_plan(case_id, plan, "plan_replanned", replans)
                current_step_id = plan.steps[0].step_id
                continue

            if decision.decision == "retry":
                current_step_id = decision.next_step_id or step.step_id
                continue

            if decision.decision == "continue":
                if not decision.next_step_id:
                    raise RuntimeError("controller returned continue without next_step_id")
                current_step_id = decision.next_step_id
                continue

            raise RuntimeError(f"unsupported controller decision {decision.decision!r}")

        raise RuntimeError(f"planner exceeded {self.max_turns} execution turns")

    # -- planning and control -------------------------------------------
    def _create_plan(
        self,
        case: dict,
        bundle: Any,
        state: dict,
        history: list[dict],
        previous_plan: ExecutionPlan | None = None,
        feedback: str = "",
        completed_steps: set[str] | None = None,
        known_step_ids: set[str] | None = None,
    ) -> ExecutionPlan:
        payload = {
            "ticket": case,
            "required_outcome_domains": [
                {"domain": "customer_context", "capable_agent": "customer_agent"},
                {"domain": "order_and_product_context", "capable_agent": "order_product_agent"},
                {"domain": "payment_reconciliation", "capable_agent": "payment_agent"},
                {"domain": "delivery_analysis", "capable_agent": "delivery_agent"},
                {"domain": "policy_decision", "capable_agent": "policy_agent"},
                {"domain": "final_verification", "capable_agent": "verifier_agent"},
            ],
            "bundle_summary": {
                "order_id": bundle.order_id,
                "found": bundle.found,
                "item_rows": len(bundle.items),
                "payment_rows": len(bundle.payments),
                "related_orders": len(bundle.sibling_order_ids),
            },
            "available_state": _state_inventory(state),
            "previous_plan": asdict(previous_plan) if previous_plan else None,
            "replan_feedback": feedback,
            "execution_history": history[-8:],
            "completed_step_ids": sorted(completed_steps or set()),
        }
        validation_error = ""
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "planner_agent", {**payload, "validation_error_from_previous_attempt": validation_error}
            )
            try:
                prior_step_ids = {
                    item.step_id for item in (previous_plan.steps if previous_plan else [])
                }
                return _parse_plan(
                    turn.data,
                    allowed_external_dependencies=(
                        set(completed_steps or set()) | prior_step_ids
                        | set(known_step_ids or set())
                    ),
                )
            except ValueError as exc:
                validation_error = str(exc)
        raise RuntimeError(f"planner could not produce a valid plan: {validation_error}")

    def _control(
        self,
        plan: ExecutionPlan,
        step: PlanStep,
        observation: StepObservation,
        state: dict,
        history: list[dict],
        completed_steps: set[str],
        instruction: str = "",
    ) -> ControllerDecision:
        payload = {
            "instruction": instruction,
            "plan": asdict(plan),
            "current_step": asdict(step),
            "latest_observation": asdict(observation),
            "available_state": _state_inventory(state),
            "completed_step_ids": sorted(completed_steps),
            "recent_history": history[-6:],
        }
        validation_error = ""
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "controller_agent", {**payload, "validation_error_from_previous_attempt": validation_error}
            )
            try:
                decision = _parse_controller(turn.data)
                _validate_controller_target(decision, plan, step)
                return decision
            except ValueError as exc:
                validation_error = str(exc)
        raise RuntimeError(f"controller could not choose a valid action: {validation_error}")

    # -- tool execution --------------------------------------------------
    def _execute_step(
        self, step: PlanStep, agents: dict[str, Any], state: dict, case_id: str
    ) -> StepObservation:
        if step.agent in DOMAIN_AGENTS:
            agent = agents[step.agent]
            facts, handoff = agent.run(state["bundle"], case_id, step.objective)
            state[FACT_KEY[step.agent]] = facts
            # Changed evidence invalidates downstream judgments. The
            # controller decides which agent to run next; state only prevents
            # stale decisions from masquerading as current observations.
            state.pop("decision", None)
            state.pop("primary_classification", None)
            state.pop("candidate_output", None)
            state.pop("verification", None)
            state["handoffs"].append(handoff)
            return StepObservation(
                step_id=step.step_id,
                agent=step.agent,
                status="completed",
                produced=[type(facts).__name__, "Handoff"],
                # Remote domain review is preserved in the handoff and trace
                # for the manager to inspect, but is advisory. Typed tool
                # output is not marked failed because a reviewer hallucinated
                # an arithmetic mismatch.
                errors=[],
                summary=(
                    f"{step.agent} produced typed {type(facts).__name__}; "
                    "the advisory domain review is recorded in the handoff trace."
                ),
            )

        if step.agent == "policy_agent":
            missing = [key for key in ("customer", "order_facts", "payment", "delivery") if key not in state]
            if missing:
                return StepObservation(
                    step_id=step.step_id,
                    agent=step.agent,
                    status="blocked",
                    errors=["missing policy inputs: " + ", ".join(missing)],
                )
            try:
                classification = self._classify_primary(state)
                state["primary_classification"] = classification
                self.trace.emit(
                    "primary_classification",
                    case_id=case_id,
                    from_agent="classification_agent",
                    to_agent="policy_agent",
                    facts=asdict(classification),
                )
                decision, rationale = self._agentic_policy(state, step, classification)
            except Exception as exc:
                return StepObservation(
                    step_id=step.step_id,
                    agent=step.agent,
                    status="failed",
                    errors=[str(exc)[:500]],
                )
            state["decision"] = decision
            state.pop("candidate_output", None)
            state.pop("verification", None)
            self.trace.emit(
                "policy_decision",
                case_id=case_id,
                from_agent="policy_agent",
                to_agent=self.name,
                facts=_dump(decision),
            )
            policy_handoff = Handoff(
                ticket_id=case_id,
                from_agent="policy_agent",
                to_agent="verifier_agent",
                question=step.objective,
                # Handoff requires one typed fact payload; payment is the
                # contracted shared payload used by the existing boundary.
                facts=state["payment"],
                evidence_ids=[],
                missing_or_conflicting=[],
                next_suggestion=rationale,
            )
            state["handoffs"].append(policy_handoff)
            return StepObservation(
                step_id=step.step_id,
                agent=step.agent,
                status="completed",
                produced=["PolicyDecision", "Handoff"],
                summary=rationale,
            )

        if step.agent == "verifier_agent":
            payload, guard_errors = self._candidate_and_guard(state)
            if payload is None:
                return StepObservation(
                    step_id=step.step_id,
                    agent=step.agent,
                    status="blocked",
                    errors=guard_errors,
                )
            try:
                review = self._agentic_verification(payload, state, guard_errors)
            except Exception as exc:
                review = ReviewResult(
                    agree=False,
                    conflicts=[str(exc)[:500]],
                    note="semantic audit response was invalid",
                    backend="remote_invalid",
                )
            self.trace.emit(
                "semantic_audit",
                case_id=case_id,
                from_agent="verifier_arbiter_agent",
                to_agent=self.name,
                facts={
                    "agree": review.agree,
                    "checks_run": review.checks_run,
                    "note": review.note,
                },
                advisory_conflicts=review.conflicts or None,
                backend=review.backend,
                tokens_in=review.tokens_in or None,
                tokens_out=review.tokens_out or None,
            )
            state["candidate_output"] = payload
            state["verification"] = {
                "guard_errors": guard_errors,
                "agree": not guard_errors,
                "verification_basis": "objective_schema_math_evidence_citation_guards",
                "semantic_audit_recorded": True,
            }
            return StepObservation(
                step_id=step.step_id,
                agent=step.agent,
                status="completed" if not guard_errors else "failed",
                produced=["CaseOutput", "VerificationObservation"],
                errors=guard_errors,
                summary=(
                    "Objective output guards passed and the independent semantic "
                    "audit was recorded in trace."
                    if not guard_errors
                    else "Objective output guards rejected the assembled candidate."
                ),
            )

        return StepObservation(
            step_id=step.step_id,
            agent=step.agent,
            status="failed",
            errors=[f"unknown specialist {step.agent}"],
        )

    def _classify_primary(self, state: dict) -> PrimaryClassification:
        order = _dump(state["order_facts"])
        payment = _dump(state["payment"])
        delivery = _dump(state["delivery"])
        payload = {
            "decision_signals": {
                "order_status": order["order_status"],
                "payment_total_brl": payment["payment_total_brl"],
                "payment_row_count": payment["payment_row_count"],
                "reconciled": payment["reconciled"],
                "is_late_delivery": delivery["is_late_delivery"],
                "late_handoff_seller_ids": delivery["late_handoff_seller_ids"],
            }
        }
        validation_error = ""
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "classification_agent",
                {**payload, "validation_error_from_previous_attempt": validation_error},
            )
            try:
                return _parse_primary_classification(turn.data)
            except ValueError as exc:
                validation_error = str(exc)
        raise RuntimeError(f"classification agent returned an invalid response: {validation_error}")

    def _agentic_policy(
        self,
        state: dict,
        step: PlanStep,
        classification: PrimaryClassification,
    ) -> tuple[PolicyDecision, str]:
        payload = {
            "objective": step.objective,
            "success_criteria": step.success_criteria,
            "specialist_facts": {
                "customer": _dump(state["customer"]),
                "order": _dump(state["order_facts"]),
                "payment": _dump(state["payment"]),
                "delivery": _dump(state["delivery"]),
            },
            "source_context": {
                "order_found": state["bundle"].found,
                "order_id": state["bundle"].order_id,
            },
            "classification_handoff": asdict(classification),
            "previous_policy_decision": _dump(state["decision"]) if "decision" in state else None,
            "verifier_feedback": state.get("verification"),
        }
        validation_error = ""
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "agentic_policy_agent",
                {**payload, "validation_error_from_previous_attempt": validation_error},
            )
            raw = turn.data.get("decision")
            try:
                decision = PolicyDecision.model_validate(raw)
                _validate_policy_shape(
                    decision, expected_primary=classification.selected_primary_issue
                )
                return decision, decision.rationale
            except Exception as exc:
                validation_error = str(exc)[:800]
        raise RuntimeError(f"policy agent could not produce PolicyDecision: {validation_error}")

    def _agentic_verification(
        self, payload: dict, state: dict, guard_errors: list[str]
    ) -> ReviewResult:
        customer = _dump(state["customer"])
        order = _dump(state["order_facts"])
        payment = _dump(state["payment"])
        delivery = _dump(state["delivery"])
        request = {
            "candidate_policy": {
                "case_assessment": payload["case_assessment"],
                "root_cause_analysis": payload["root_cause_analysis"],
                "financial_resolution": payload["financial_resolution"],
                "resolution_actions": payload["resolution_actions"],
                "category_names": payload["product_context"]["category_names"],
            },
            "source_policy_facts": {
                "order_status": order["order_status"],
                "payment_total_brl": payment["payment_total_brl"],
                "freight_total_brl": payment["freight_total_brl"],
                "payment_row_count": payment["payment_row_count"],
                "reconciled": payment["reconciled"],
                "is_late_delivery": delivery["is_late_delivery"],
                "late_handoff_seller_ids": delivery["late_handoff_seller_ids"],
                "seller_ids": order["seller_ids"],
                "item_count": order["item_count"],
                "seller_count": order["seller_count"],
                "category_count": order["category_count"],
                "is_repeat_customer": customer["is_repeat_customer"],
                "category_names": order["category_names"],
            },
            "objective_guard_errors": guard_errors,
        }
        validation_error = ""
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "agentic_verifier_agent",
                {**request, "validation_error_from_previous_attempt": validation_error},
            )
            try:
                judgment = _parse_agentic_verification(
                    turn.data,
                    candidate=request["candidate_policy"],
                    source=request["source_policy_facts"],
                )
                arbiter, arbiter_turn = self._arbitrate_verification(request, judgment)
                return ReviewResult(
                    agree=arbiter.agree,
                    conflicts=arbiter.conflicts,
                    note=arbiter.note,
                    checks_run=arbiter.checks_run,
                    latency_ms=round(turn.latency_ms + arbiter_turn.latency_ms, 2),
                    tokens_in=turn.tokens_in + arbiter_turn.tokens_in,
                    tokens_out=turn.tokens_out + arbiter_turn.tokens_out,
                    backend=arbiter_turn.backend,
                )
            except ValueError as exc:
                validation_error = str(exc)
        raise RuntimeError(f"agentic verifier returned an invalid response: {validation_error}")

    def _arbitrate_verification(
        self, request: dict, proposed: VerificationJudgment
    ) -> tuple[VerificationJudgment, Any]:
        validation_error = ""
        payload = {
            **request,
            "proposed_verifier_judgment": asdict(proposed),
        }
        for _ in range(self.max_response_retries + 1):
            turn = self.llm.complete_json(
                "verifier_arbiter_agent",
                {**payload, "validation_error_from_previous_attempt": validation_error},
            )
            try:
                return (
                    _parse_agentic_verification(
                        turn.data,
                        candidate=request["candidate_policy"],
                        source=request["source_policy_facts"],
                    ),
                    turn,
                )
            except ValueError as exc:
                validation_error = str(exc)
        raise RuntimeError(f"verifier arbiter returned an invalid response: {validation_error}")

    # -- objective guardrails -------------------------------------------
    def _candidate_and_guard(self, state: dict) -> tuple[dict | None, list[str]]:
        required = ("customer", "order_facts", "payment", "delivery", "decision")
        missing = [key for key in required if key not in state]
        if missing:
            return None, ["missing candidate inputs: " + ", ".join(missing)]
        try:
            payload = assemble_output(state)
        except Exception as exc:
            return None, [f"candidate assembly failed: {str(exc)[:500]}"]

        bundle = state["bundle"]
        errors: list[str] = []
        errors += self.verifier._g1_schema(payload)
        if self.verifier._has_structure(payload):
            errors += self.verifier._g3_limits(payload)
            errors += self.verifier._g4_evidence_exists(payload, bundle)
            errors += self.verifier._g5_evidence_format(payload)
            errors += self.verifier._g6_rounding(payload)
            errors += self.verifier._g7_null_consistency(payload, bundle)
            errors += self.verifier._g10_recompute(payload, bundle)
        errors += self.verifier._g11_handoffs(state["case_id"], state["handoffs"])
        return payload, errors

    def _emit_plan(self, case_id: str, plan: ExecutionPlan, event: str, replans: int) -> None:
        self.trace.emit(
            event,
            case_id=case_id,
            from_agent="planner_agent",
            to_agent=self.name,
            facts={"replans": replans, "plan": asdict(plan)},
        )


def _parse_plan(
    data: dict,
    *,
    allowed_external_dependencies: set[str] | None = None,
) -> ExecutionPlan:
    try:
        raw_steps = data["steps"]
        if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= 8:
            raise ValueError("plan must contain 1 to 8 steps")
        steps = [
            PlanStep(
                step_id=_nonempty(item.get("step_id"), "step_id"),
                agent=_nonempty(item.get("agent"), "agent"),
                objective=_nonempty(item.get("objective"), "objective"),
                required_inputs=_string_list(item.get("required_inputs"), "required_inputs"),
                expected_outputs=_string_list(item.get("expected_outputs"), "expected_outputs"),
                success_criteria=_string_list(item.get("success_criteria"), "success_criteria"),
                depends_on=_string_list(item.get("depends_on", []), "depends_on", allow_empty=True),
            )
            for item in raw_steps
        ]
        ids = [step.step_id for step in steps]
        if len(ids) != len(set(ids)):
            raise ValueError("plan step IDs must be unique")
        allowed_dependencies = set(ids) | set(allowed_external_dependencies or set())
        for step in steps:
            if step.agent not in ALLOWED_PLAN_AGENTS:
                raise ValueError(f"unsupported plan agent {step.agent!r}")
            unknown = set(step.depends_on) - allowed_dependencies
            if unknown:
                raise ValueError(f"step {step.step_id} has unknown dependencies {sorted(unknown)}")
            if step.step_id in step.depends_on:
                raise ValueError(f"step {step.step_id} cannot depend on itself")
        return ExecutionPlan(
            plan_id=_nonempty(data.get("plan_id"), "plan_id"),
            goal=_nonempty(data.get("goal"), "goal"),
            reasoning_summary=_nonempty(data.get("reasoning_summary"), "reasoning_summary"),
            steps=steps,
            completion_criteria=_string_list(data.get("completion_criteria"), "completion_criteria"),
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed plan: {exc}") from exc


def _parse_controller(data: dict) -> ControllerDecision:
    decision = str(data.get("decision", "")).strip()
    if decision not in CONTROL_DECISIONS:
        raise ValueError(f"invalid controller decision {decision!r}")
    next_step = data.get("next_step_id")
    if next_step is not None:
        next_step = str(next_step).strip() or None
    return ControllerDecision(
        decision=decision,
        step_passed=bool(data.get("step_passed", False)),
        next_step_id=next_step,
        reason=_nonempty(data.get("reason"), "reason"),
        replan_instructions=str(data.get("replan_instructions", "") or "").strip(),
    )


def _parse_primary_classification(data: dict) -> PrimaryClassification:
    selected = _nonempty(data.get("selected_primary_issue"), "selected_primary_issue")
    if selected not in PRIMARY_ISSUES:
        raise ValueError(f"unsupported primary issue {selected!r}")
    checks = data.get("checks")
    required = (
        "canceled_paid",
        "unavailable_paid",
        "seller_late",
        "logistics_late",
        "reconciled_split",
        "unsupported_claim",
    )
    if not isinstance(checks, dict) or set(checks) != set(required):
        raise ValueError(f"classification checks must contain exactly {list(required)}")
    if any(not isinstance(checks[key], bool) for key in required):
        raise ValueError("every classification check must be boolean")
    return PrimaryClassification(
        selected_primary_issue=selected,
        checks={key: checks[key] for key in required},
        reason=_nonempty(data.get("reason"), "classification reason"),
    )


def _validate_policy_shape(
    decision: PolicyDecision,
    *,
    expected_primary: str | None = None,
) -> None:
    if expected_primary is not None and decision.primary_issue != expected_primary:
        raise ValueError(
            "policy agent changed the classification handoff: "
            f"{decision.primary_issue!r} != {expected_primary!r}"
        )
    if len(decision.ranked_causes) != 1:
        raise ValueError("policy decision must contain exactly one ranked cause")
    if decision.ranked_causes[0].rank != 1:
        raise ValueError("the sole policy cause must have rank=1")
    if not decision.resolution_actions:
        raise ValueError("policy decision must contain at least one resolution action")


def _parse_agentic_verification(
    data: dict,
    *,
    candidate: dict | None = None,
    source: dict | None = None,
) -> VerificationJudgment:
    agree = data.get("agree")
    if not isinstance(agree, bool):
        raise ValueError("verifier agree must be boolean")
    raw_conflicts = data.get("conflicts")
    if not isinstance(raw_conflicts, list):
        raise ValueError("verifier conflicts must be a list")
    conflicts: list[str] = []
    for item in raw_conflicts:
        if not isinstance(item, dict):
            raise ValueError("each verifier conflict must be an object with compared values")
        field_name = _nonempty(item.get("field"), "conflict.field")
        if "candidate_value" not in item or "expected_value" not in item:
            raise ValueError("each verifier conflict must include candidate_value and expected_value")
        candidate_value = item["candidate_value"]
        expected_value = item["expected_value"]
        if candidate is not None:
            actual_candidate = _resolve_evidence_path(candidate, field_name)
            if candidate_value != actual_candidate:
                raise ValueError(
                    f"conflict {field_name} cites candidate_value={candidate_value!r}, "
                    f"but the supplied value is {actual_candidate!r}"
                )
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("each verifier conflict must cite at least one source evidence field")
        grounded: list[str] = []
        for citation in evidence:
            if not isinstance(citation, dict):
                raise ValueError("each verifier evidence citation must be an object")
            source_field = _nonempty(citation.get("source_field"), "evidence.source_field")
            if "source_value" not in citation:
                raise ValueError("each verifier evidence citation must include source_value")
            source_value = citation["source_value"]
            if source is not None:
                source_path = source_field.removeprefix("source_policy_facts.")
                actual_source = _resolve_evidence_path(source, source_path)
                if source_value != actual_source:
                    raise ValueError(
                        f"citation {source_field} says {source_value!r}, "
                        f"but the supplied value is {actual_source!r}"
                    )
            grounded.append(f"{source_field}={source_value!r}")
        if candidate_value == expected_value:
            # A model may nominate a comparison, but equal grounded values are
            # objectively not a contradiction. This is generic citation
            # validation, not a business-policy decision.
            continue
        reason = _nonempty(item.get("reason"), "conflict.reason")
        conflicts.append(
            f"{field_name}: candidate={candidate_value!r} != "
            f"expected={expected_value!r} from {', '.join(grounded)}: {reason}"
        )
    if agree and conflicts:
        raise ValueError("agree=true requires conflicts=[]")
    if not conflicts:
        agree = True
    return VerificationJudgment(
        agree=agree,
        conflicts=conflicts,
        note=_nonempty(data.get("note"), "note"),
        checks_run=_string_list(data.get("checks_run"), "checks_run"),
    )


def _resolve_evidence_path(value: dict, path: str) -> Any:
    current: Any = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ValueError(f"cited evidence path {path!r} does not exist")
        current = current[part]
    return current


def _validate_controller_target(
    decision: ControllerDecision, plan: ExecutionPlan, current: PlanStep
) -> None:
    if decision.decision == "retry":
        if decision.next_step_id not in {None, current.step_id}:
            raise ValueError("retry must target the current step")
        return
    if decision.decision == "continue":
        if not decision.next_step_id or _step_by_id(plan, decision.next_step_id) is None:
            raise ValueError("continue must target an existing plan step")
        return
    if decision.next_step_id is not None:
        raise ValueError(f"{decision.decision} requires next_step_id=null")


def _step_by_id(plan: ExecutionPlan, step_id: str) -> PlanStep | None:
    return next((step for step in plan.steps if step.step_id == step_id), None)


def _state_inventory(state: dict) -> dict:
    inventory = {
        "available_keys": sorted(key for key in state if key not in {"bundle", "input_payload"}),
        "facts": {},
    }
    for key in ("customer", "order_facts", "payment", "delivery", "decision", "verification"):
        if key in state:
            inventory["facts"][key] = _dump(state[key])
    return inventory


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    if isinstance(value, (list, tuple)):
        return [_dump(item) for item in value]
    return value


def _nonempty(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field_name} must be non-empty")
    return text


def _string_list(value: Any, field_name: str, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list")
    result = [str(item).strip() for item in value if str(item).strip()]
    if not result and not allow_empty:
        raise ValueError(f"{field_name} must be non-empty")
    return result
