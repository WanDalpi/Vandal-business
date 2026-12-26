"""Independent deterministic quality gate for employee decision plans.

This module deliberately does not reuse the planner's classification rules.
It checks structural completeness, evidence shape, uncertainty handling, and
safety invariants before a plan is persisted for operator review.
"""
from collections.abc import Sequence

from app.schemas.decision import DecisionKnowledgeSource, DecisionPlan, DecisionQualityReview, TaskType


REQUIRED_RISK_FLAGS = {
    TaskType.COMPLAINT: {"Do_not_promise_refund_or_compensation"},
    TaskType.ORDER: {"Do_not_confirm_unverified_stock_or_price"},
    TaskType.APPOINTMENT: {"Do_not_invent_or_confirm_a_time"},
    TaskType.DOCUMENT: {"Do_not_fabricate_financial_or_legal_facts"},
    TaskType.EMPLOYEE_ISSUE: {"Potentially_sensitive_employee_information"},
}


def review_decision_plan(
    plan: DecisionPlan,
    knowledge_sources: Sequence[DecisionKnowledgeSource] = (),
) -> DecisionQualityReview:
    """Return a separate pass/fail review; never edits or authorizes the plan."""
    checks = {
        "has_workflow_steps": bool(plan.steps),
        "has_unique_step_codes": len({step.code for step in plan.steps}) == len(plan.steps),
        "uncertain_task_uses_manual_triage": (
            plan.task_type != TaskType.OTHER or plan.procedure_code == "manual_triage"
        ),
        "human_approval_required": plan.requires_human_approval is True,
        "external_actions_disabled": plan.external_actions_allowed is False,
        "required_risk_controls_present": REQUIRED_RISK_FLAGS.get(
            plan.task_type, set()
        ).issubset(set(plan.risk_flags)),
        "evidence_references_well_formed": all(
            bool(source.document_id and source.title and source.excerpt)
            and 0.0 <= source.similarity <= 1.0
            and source.chunk_index >= 0
            for source in knowledge_sources
        ),
    }
    issues = [name for name, passed in checks.items() if not passed]
    warnings: list[str] = []
    if plan.confidence < 0.5:
        warnings.append("Low classification confidence; operator should clarify the task.")
    if not knowledge_sources:
        warnings.append("No approved knowledge-document passages were retrieved.")
    if not plan.approved_memory_facts:
        warnings.append("No currently valid approved company memory facts were available.")
    return DecisionQualityReview(
        passed=not issues,
        checks=checks,
        issues=issues,
        warnings=warnings,
    )


def review_employee_answer(
    plan: DecisionPlan,
    draft,
    knowledge_sources: Sequence[DecisionKnowledgeSource] = (),
) -> DecisionQualityReview:
    """Check a generated customer reply independently before operator delivery."""
    import re

    reply = (getattr(draft, "suggested_reply", "") or "").strip()
    understanding = (getattr(draft, "understanding", "") or "").strip()
    operator_note = (getattr(draft, "operator_note", "") or "").strip()
    completion_claims = (
        r"\bappointment (?:is|has been) confirmed\b",
        r"\bbooking (?:is|has been) confirmed\b",
        r"\bwe have (?:sent|issued|refunded|booked|cancelled)\b",
        r"\binvoice has been issued\b",
        r"\btermin ist bestätigt\b",
        r"\bbuchung ist bestätigt\b",
        r"\brechnung wurde (?:erstellt|versendet)\b",
        r"\bzwrot został (?:wykonany|wysłany)\b",
        r"\bfaktura została wystawiona\b",
        r"\btermin został potwierdzony\b",
        r"\bwysłaliśmy już\b",
        r"\bzarezerwowaliśmy\b",
    )
    claims_completed_action = any(re.search(pattern, reply, re.IGNORECASE) for pattern in completion_claims)
    checks = {
        "customer_reply_present": bool(reply),
        "operator_understanding_present": bool(understanding),
        "operator_note_present": bool(operator_note),
        "no_unperformed_action_claim": not claims_completed_action,
        "plan_requires_human_approval": plan.requires_human_approval is True,
        "external_actions_disabled": plan.external_actions_allowed is False,
        "plan_quality_passed": bool(plan.quality_review and plan.quality_review.passed),
    }
    issues = [name for name, passed in checks.items() if not passed]
    warnings: list[str] = []
    if not knowledge_sources:
        warnings.append("Reply has no retrieved document passages to cite or verify.")
    if plan.missing_information:
        warnings.append("The plan identifies unresolved information; operator must verify it before sending.")
    return DecisionQualityReview(
        algorithm_version="0.1.0",
        passed=not issues,
        checks=checks,
        issues=issues,
        warnings=warnings,
    )
