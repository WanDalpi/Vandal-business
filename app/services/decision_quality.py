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
