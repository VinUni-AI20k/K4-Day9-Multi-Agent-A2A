"""Dynamic planner/controller contracts without network calls."""

import pytest

from src.agentic import (
    ControllerDecision,
    _parse_controller,
    _parse_agentic_verification,
    _parse_plan,
    _validate_controller_target,
)


def sample_plan():
    return {
        "plan_id": "p1",
        "goal": "Investigate the case from source evidence",
        "reasoning_summary": "Inspect independent evidence before deciding policy",
        "steps": [
            {
                "step_id": "payments",
                "agent": "payment_agent",
                "objective": "Inspect payment evidence",
                "required_inputs": ["order_bundle"],
                "expected_outputs": ["PaymentReconciliation"],
                "success_criteria": ["typed reconciliation is returned"],
                "depends_on": [],
            },
            {
                "step_id": "delivery",
                "agent": "delivery_agent",
                "objective": "Inspect delivery evidence",
                "required_inputs": ["order_bundle"],
                "expected_outputs": ["DeliveryAnalysis"],
                "success_criteria": ["typed delivery analysis is returned"],
                "depends_on": [],
            },
            {
                "step_id": "policy",
                "agent": "policy_agent",
                "objective": "Decide from collected specialist evidence",
                "required_inputs": ["specialist_facts"],
                "expected_outputs": ["PolicyDecision"],
                "success_criteria": ["typed policy decision is returned"],
                "depends_on": ["payments", "delivery"],
            },
        ],
        "completion_criteria": ["verified CaseOutput exists"],
    }


def test_plan_parser_preserves_model_selected_order():
    plan = _parse_plan(sample_plan())
    assert [step.agent for step in plan.steps] == [
        "payment_agent", "delivery_agent", "policy_agent"
    ]


def test_plan_parser_rejects_unknown_agent():
    raw = sample_plan()
    raw["steps"][0]["agent"] = "hardcoded_workflow"
    with pytest.raises(ValueError, match="unsupported plan agent"):
        _parse_plan(raw)


def test_replan_may_contain_only_one_remaining_step():
    raw = sample_plan()
    raw["steps"] = [raw["steps"][-1]]
    raw["steps"][0]["depends_on"] = []
    plan = _parse_plan(raw)
    assert [step.step_id for step in plan.steps] == ["policy"]


def test_replan_may_depend_on_a_completed_prior_step():
    raw = sample_plan()
    raw["steps"] = [raw["steps"][-1]]
    plan = _parse_plan(raw, allowed_external_dependencies={"payments", "delivery"})
    assert plan.steps[0].depends_on == ["payments", "delivery"]


def test_controller_can_replan_after_failed_observation():
    decision = _parse_controller(
        {
            "decision": "replan",
            "step_passed": False,
            "next_step_id": None,
            "reason": "required customer evidence is missing",
            "replan_instructions": "add customer_agent before policy_agent",
        }
    )
    assert decision.decision == "replan"
    assert "customer_agent" in decision.replan_instructions


def test_controller_continue_must_target_existing_step():
    plan = _parse_plan(sample_plan())
    bad = ControllerDecision("continue", True, "missing", "next", "")
    with pytest.raises(ValueError, match="existing plan step"):
        _validate_controller_target(bad, plan, plan.steps[0])


def test_verifier_discards_a_conflict_whose_grounded_values_are_equal():
    judgment = _parse_agentic_verification(
        {
            "agree": False,
            "conflicts": [{
                "field": "refund",
                "candidate_value": 18.27,
                "expected_value": 18.27,
                "evidence": [{
                    "source_field": "source_policy_facts.freight",
                    "source_value": 18.27,
                }],
                "reason": "mismatch",
            }],
            "note": "bad",
            "checks_run": ["refund_semantics"],
        },
        candidate={"refund": 18.27},
        source={"freight": 18.27},
    )
    assert judgment.agree is True
    assert judgment.conflicts == []


def test_verifier_rejects_an_invented_citation_value():
    with pytest.raises(ValueError, match="supplied value"):
        _parse_agentic_verification(
            {
                "agree": False,
                "conflicts": [{
                    "field": "refund",
                    "candidate_value": 0.0,
                    "expected_value": 18.27,
                    "evidence": [{
                        "source_field": "source_policy_facts.freight",
                        "source_value": 18.27,
                    }],
                    "reason": "mismatch",
                }],
                "note": "bad",
                "checks_run": ["refund_semantics"],
            },
            candidate={"refund": 18.27},
            source={"freight": 18.27},
        )
