"""Policy agent (seat M4).

The decision itself comes from ``src.policy.rules.decide`` -- a pure function
with no I/O and no model call.  This agent adds the two things the rule engine
cannot do on its own:

1. **Negotiation.**  When the incoming facts contain a cross-domain tension
   (an order that is late with nobody late, a split payment on a late order,
   a paid order with no item rows, a cancelled order carrying delivery
   timestamps) the agent sends a clarification request *back* to the specific
   domain agent and waits for its answer before locking the decision.  Those
   round-two envelopes are what make the trace a real A2A log.

2. **Review.** A model is shown the facts and the locked decision and may raise
   advisory conflicts. It writes the explanation and trace but cannot change
   any submitted field, including confidence.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from src.contracts import Handoff, PolicyDecision, RankedCause, ResponsibleParty
from src.llm import ReviewResult
from src.policy.rules import DecisionResult, build_evidence_ids, decide
from src.trace import NullTrace


class ClarificationRequest:
    """A round-two question addressed to one domain agent."""

    __slots__ = ("target", "question", "reason")

    def __init__(self, target: str, question: str, reason: str) -> None:
        self.target = target
        self.question = question
        self.reason = reason


def detect_clarifications(
    order_facts: Any, payment: Any, delivery: Any, domain_handoffs: list[Handoff] | None = None
) -> list[ClarificationRequest]:
    """Find genuine cross-domain tensions worth a second round of A2A."""
    requests: list[ClarificationRequest] = []

    if delivery.is_late_delivery and not delivery.late_handoff_seller_ids:
        requests.append(
            ClarificationRequest(
                "delivery_agent",
                "Đơn giao trễ nhưng không seller nào bị đánh dấu bàn giao muộn. "
                "Xác nhận mọi seller đều bàn giao đúng hạn trước khi quy trách nhiệm cho đơn vị vận chuyển?",
                "late_delivery_without_late_seller",
            )
        )

    if payment.payment_row_count >= 2 and delivery.is_late_delivery:
        requests.append(
            ClarificationRequest(
                "payment_agent",
                "Đơn có nhiều payment row và giao trễ. Xác nhận split payment đã khớp tiền "
                "để hạ split_payment xuống secondary issue?",
                "split_payment_on_late_order",
            )
        )

    if order_facts.item_count == 0 and payment.payment_total_brl > 0:
        requests.append(
            ClarificationRequest(
                "order_product_agent",
                "Đơn đã thanh toán nhưng không có item row. Xác nhận đây là dữ liệu nguồn "
                "chứ không phải lỗi join?",
                "paid_order_without_items",
            )
        )

    if order_facts.order_status in {"canceled", "unavailable"} and delivery.estimated_delivery_at:
        requests.append(
            ClarificationRequest(
                "delivery_agent",
                f"Đơn ở trạng thái {order_facts.order_status} nhưng vẫn có mốc giao hàng dự kiến. "
                "Xác nhận không có lần giao hàng nào xảy ra?",
                "terminal_status_with_delivery_dates",
            )
        )

    # LLM specialist objections are not silently discarded. Route one focused
    # re-check to the agent that owns the disputed functions; deterministic
    # G1-G11 remains the final arbiter if the reviewer is mistaken.
    already_targeted = {(request.target, request.reason) for request in requests}
    for handoff in domain_handoffs or []:
        conflicts = list(handoff.missing_or_conflicting or [])
        if not conflicts or handoff.from_agent not in {
            "customer_agent", "order_product_agent", "payment_agent", "delivery_agent"
        }:
            continue
        reason = f"{handoff.from_agent}_review_conflict"
        if (handoff.from_agent, reason) in already_targeted:
            continue
        requests.append(
            ClarificationRequest(
                handoff.from_agent,
                "Reviewer đã nêu các field cần kiểm tra lại: "
                + "; ".join(str(value) for value in conflicts[:5])
                + ". Hãy chạy lại từng function sở hữu, đối chiếu tool attestation và trả lời bằng evidence nguồn?",
                reason,
            )
        )
        already_targeted.add((handoff.from_agent, reason))

    return requests


class PolicyAgent:
    """Deterministic engine plus negotiation and review."""

    name = "policy_agent"

    def __init__(self, llm: Any | None = None, trace: Any | None = None) -> None:
        self.llm = llm
        self.trace = trace or NullTrace()

    # -- main entry -------------------------------------------------------
    def run(self, state: dict, agents: dict | None = None) -> tuple[PolicyDecision, Handoff, list[Handoff]]:
        case_id = state["case_id"]
        bundle = state["bundle"]
        customer = state["customer"]
        order_facts = state["order_facts"]
        payment = state["payment"]
        delivery = state["delivery"]

        self.trace.emit("agent_start", case_id=case_id, from_agent=self.name)

        # Round two: ask the owning agent before committing.
        negotiation, notes = self._negotiate(case_id, bundle, state, agents or {})

        result = decide(order_facts, payment, delivery, customer, bundle=bundle)
        review = self._review(case_id, result, customer, order_facts, payment, delivery)
        conflicts = review.conflicts

        rationale = self._rationale(result, notes, conflicts, review.note)
        final = replace(result, rationale=rationale)

        decision = _to_contract(final)
        handoff = Handoff(
            ticket_id=case_id,
            from_agent=self.name,
            to_agent="verifier_agent",
            question="Kiểm chứng quyết định EC_POLICY_V2 với evidence đã grounding.",
            facts=payment,
            evidence_ids=build_evidence_ids(bundle, final),
            missing_or_conflicting=conflicts,
            next_suggestion=f"Chạy gate G1-G11 cho primary_issue={final.primary_issue}.",
        )

        self.trace.emit(
            "policy_decision",
            case_id=case_id,
            from_agent=self.name,
            facts={
                "primary_issue": final.primary_issue,
                "secondary_issues": final.secondary_issues,
                "case_status": final.case_status,
                "confidence": final.confidence,
                "recommended_refund_brl": final.recommended_refund_brl,
                "resolution_actions": final.resolution_actions,
                "negotiation_rounds": len(negotiation),
                "review_backend": review.backend,
                "review_checks": review.checks_run,
                "review_note": review.note or None,
            },
            evidence_ids=handoff.evidence_ids,
            missing_or_conflicting=conflicts or None,
        )
        self.trace.emit_handoff(handoff)
        self.trace.emit("agent_end", case_id=case_id, from_agent=self.name)
        return decision, handoff, negotiation

    # -- negotiation ------------------------------------------------------
    def _negotiate(self, case_id: str, bundle: Any, state: dict, agents: dict) -> tuple[list[Handoff], list[str]]:
        requests = detect_clarifications(
            state["order_facts"], state["payment"], state["delivery"], state.get("domain_handoffs")
        )
        replies: list[Handoff] = []
        notes: list[str] = []
        fact_key = {
            "delivery_agent": "delivery",
            "payment_agent": "payment",
            "order_product_agent": "order_facts",
            "customer_agent": "customer",
        }

        for request in requests:
            ask = Handoff(
                ticket_id=case_id,
                from_agent=self.name,
                to_agent=request.target,
                question=request.question,
                facts=state[fact_key[request.target]],
                evidence_ids=[],
                missing_or_conflicting=[request.reason],
                next_suggestion="Xác nhận lại từ dòng dữ liệu gốc trước khi chốt quyết định.",
            )
            self.trace.emit_handoff(ask)

            agent = agents.get(request.target)
            if agent is None:
                continue
            reply = agent.answer(bundle, case_id, state[fact_key[request.target]], request.question)
            replies.append(reply)
            notes.append(f"[{request.reason}] {reply.next_suggestion}")

        return replies, notes

    # -- review -----------------------------------------------------------
    def _review(self, case_id: str, result: DecisionResult, *facts: Any) -> ReviewResult:
        if self.llm is None:
            return ReviewResult(backend="disabled")
        payload = {
            "customer": _dump(facts[0]),
            "order": _dump(facts[1]),
            "payment": _dump(facts[2]),
            "delivery": _dump(facts[3]),
            "_policy_tool_attestation": {
                "function": "src.policy.rules.decide",
                "failed_checks": [],
                "closed_enum_contract": "EC_POLICY_V2",
            },
        }
        try:
            review = self.llm.review(
                agent=self.name,
                question="Quyết định đã khoá có mâu thuẫn với dữ kiện không?",
                facts=result.model_dump(),
                raw=payload,
            )
            return review
        except Exception as exc:
            if getattr(self.llm, "require_remote", False):
                raise
            self.trace.emit("error", case_id=case_id, from_agent=self.name, error=str(exc)[:200])
            return ReviewResult(backend="error")

    @staticmethod
    def _rationale(
        result: DecisionResult, notes: list[str], conflicts: list[str], reviewer_note: str = ""
    ) -> str:
        parts = [
            f"EC_POLICY_V2 chọn {result.primary_issue} theo thứ tự ưu tiên; "
            f"refund {result.recommended_refund_brl} BRL, case_status {result.case_status}."
        ]
        parts.extend(notes)
        if reviewer_note.strip():
            parts.append(reviewer_note.strip())
        if conflicts:
            parts.append("Reviewer nêu: " + "; ".join(conflicts))
        return " ".join(parts)


def _to_contract(result: DecisionResult) -> PolicyDecision:
    return PolicyDecision(
        primary_issue=result.primary_issue,
        secondary_issues=result.secondary_issues,
        case_status=result.case_status,
        confidence=result.confidence,
        ranked_causes=[RankedCause(cause_code=c.cause_code, rank=c.rank) for c in result.ranked_causes],
        responsible_parties=[
            ResponsibleParty(party_type=p.party_type, party_id=p.party_id) for p in result.responsible_parties
        ],
        recommended_refund_brl=result.recommended_refund_brl,
        resolution_actions=result.resolution_actions,
        rationale=result.rationale,
    )


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    return dict(vars(value))
