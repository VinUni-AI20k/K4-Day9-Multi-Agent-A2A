"""Prompt wiring and dispatch safety tests; no network calls."""

from src.llm import LLMClient, _system_prompt_for, _valid_dispatch_question


def test_specialist_prompt_contains_shared_and_domain_context():
    prompt = _system_prompt_for("order_product_agent")
    assert "Portuguese product taxonomy" in prompt
    assert "resolve_portuguese_categories" in prompt
    assert "item_total_brl` / `freight_total_brl` are `0.0" in prompt


def test_coordinator_prompt_has_capabilities_but_not_reviewer_envelope():
    prompt = _system_prompt_for("coordinator_agent")
    assert "Specialist capability catalogue" in prompt
    assert "dispatcher only" in prompt
    assert "checks_run" not in prompt


def test_agentic_prompts_define_plan_control_and_policy_contracts():
    assert "dynamic investigation planning" in _system_prompt_for("planner_agent")
    assert "continue or replan" in _system_prompt_for("controller_agent")
    assert "No Python policy rule will choose" in _system_prompt_for("agentic_policy_agent")
    assert "evaluate one precedence function" in _system_prompt_for("classification_agent")
    assert "independent policy and output critique" in _system_prompt_for(
        "agentic_verifier_agent"
    )
    assert "audit the critic against cited facts" in _system_prompt_for(
        "verifier_arbiter_agent"
    )


def test_dispatch_validator_rejects_answer_objects_and_accepts_questions():
    assert _valid_dispatch_question("Hãy kiểm tra từng payment row và trả về PaymentReconciliation?")
    assert not _valid_dispatch_question('{"payment_total_brl": 100.0}')
    assert not _valid_dispatch_question("Payment total is correct")


def test_disabled_client_dispatches_without_network():
    result = LLMClient(enabled=False).dispatch(ticket={}, datastore_summary={})
    assert result.backend == "disabled"
    assert result.questions == {}
