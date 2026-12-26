import pytest

from app.schemas.decision import TaskType
from app.services.decision_engine import build_decision_plan


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Guten Tag, meine Lieferung ist beschädigt. Ich möchte reklamieren.", TaskType.COMPLAINT),
        ("Dzień dobry, mam reklamację, produkt jest uszkodzony.", TaskType.COMPLAINT),
        ("I would like to place an order for two desks.", TaskType.ORDER),
        ("Chciałbym umówić wizytę w przyszłym tygodniu.", TaskType.APPOINTMENT),
        ("Bitte senden Sie mir eine Rechnung und einen Vertrag.", TaskType.DOCUMENT),
        ("My employee needs sick leave information.", TaskType.EMPLOYEE_ISSUE),
        ("Mam pytanie o wasze usługi.", TaskType.INQUIRY),
        ("Hello there.", TaskType.OTHER),
    ],
)
def test_multilingual_task_classification(message, expected):
    plan = build_decision_plan(message)
    assert plan.task_type == expected


def test_decision_plan_is_explainable_and_never_executes_actions():
    plan = build_decision_plan("My order is damaged; I want to complain.")
    assert plan.task_type == TaskType.COMPLAINT
    assert plan.matched_signals
    assert plan.procedure_code == "complaint_intake"
    assert plan.steps
    assert plan.requires_human_approval is True
    assert plan.external_actions_allowed is False


def test_ambiguous_message_falls_back_to_manual_triage():
    plan = build_decision_plan("I need an appointment and an invoice for my order.")
    assert plan.task_type == TaskType.OTHER
    assert "Task_type_uncertain" in plan.risk_flags


def test_company_context_reports_only_present_field_names():
    plan = build_decision_plan(
        "Guten Tag, ich habe eine Frage.",
        {"company_name": "Example GmbH", "industry": "Service", "services": [], "confirmed_facts": {}},
    )
    assert plan.known_company_context == ["company_name", "industry"]


def test_empty_company_context_is_not_treated_as_known_facts():
    plan = build_decision_plan("Unbekannte Anfrage", {})
    assert plan.known_company_context == []


def test_independent_quality_gate_passes_safe_plan_and_reports_missing_evidence():
    from app.services.decision_quality import review_decision_plan

    plan = build_decision_plan("My package is damaged and I want to complain.")
    review = review_decision_plan(plan)
    assert review.passed is True
    assert review.checks["human_approval_required"] is True
    assert review.checks["external_actions_disabled"] is True
    assert "No approved knowledge-document passages were retrieved." in review.warnings


def test_independent_quality_gate_rejects_plan_that_allows_external_actions():
    from app.services.decision_quality import review_decision_plan

    plan = build_decision_plan("My package is damaged and I want to complain.")
    plan.external_actions_allowed = True
    review = review_decision_plan(plan)
    assert review.passed is False
    assert "external_actions_disabled" in review.issues
