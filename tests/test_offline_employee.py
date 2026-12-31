"""Tests for explicitly offline, deterministic employee reply drafts."""
import pytest

from app.schemas.decision import TaskType
from app.services.decision_engine import build_decision_plan
from app.services.offline_employee import (
    OfflineDraftLanguageError,
    build_offline_employee_draft,
)


@pytest.mark.parametrize(
    ("locale", "disclaimer"),
    [
        ("pl", "nie oznacza uznania reklamacji"),
        ("de", "weder die anerkennung der reklamation"),
        ("en", "does not confirm acceptance of liability"),
        ("tr", "anlamına gelmez"),
        ("uk", "не означає визнання"),
        ("ar", "لا تعني هذه الرسالة الإقرار"),
    ],
)
def test_offline_complaint_template_exists_in_supported_languages(locale, disclaimer):
    plan = build_decision_plan(
        "Moja dostawa jest uszkodzona, chcę złożyć reklamację."
    )
    assert plan.task_type == TaskType.COMPLAINT

    draft = build_offline_employee_draft(
        decision_plan=plan,
        reply_language=locale,
        operator_language="pl",
    )

    assert draft.suggested_reply
    assert draft.understanding
    assert draft.operator_note
    assert draft.missing_information
    assert draft.risk_flags
    assert disclaimer in draft.suggested_reply.lower()


def test_offline_appointment_template_never_confirms_a_booking():
    plan = build_decision_plan("I need an appointment next week.")
    draft = build_offline_employee_draft(
        decision_plan=plan,
        reply_language="en",
        operator_language="en",
    )

    assert plan.task_type == TaskType.APPOINTMENT
    assert "No appointment has been booked or confirmed" in draft.suggested_reply
    assert "Do not confirm or book a time" in draft.risk_flags[0]


def test_offline_templates_reject_unsupported_reply_language():
    plan = build_decision_plan("The delivery is damaged.")
    with pytest.raises(OfflineDraftLanguageError):
        build_offline_employee_draft(
            decision_plan=plan,
            reply_language="fr",
            operator_language="en",
        )
