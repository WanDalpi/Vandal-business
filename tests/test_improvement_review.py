from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.services.improvement_observer import ImprovementFinding
from app.services.improvement_proposals import build_improvement_proposals
from app.services.improvement_review import (
    improvement_proposal_digest,
    record_improvement_review,
)


def proposal():
    finding = ImprovementFinding(
        task_key="customer_complaint",
        language="de",
        algorithm_version="decision-v1",
        failure_code="classification_mismatch",
        sample_size=12,
        failure_count=4,
        failure_rate=4 / 12,
        evidence_event_ids=(uuid4(), uuid4(), uuid4(), uuid4()),
        uncertainty="Small synthetic sample; investigate, do not assume root cause.",
        recommended_next_test="Run a held-out synthetic set for this language.",
    )
    return build_improvement_proposals([finding])[0]


def test_review_receipt_is_bound_to_exact_proposal_and_non_executable():
    source = proposal()
    reviewed_at = datetime.now(timezone.utc)

    receipt = record_improvement_review(
        source,
        reviewer_subject="auth0|owner-subject",
        decision="approve_investigation",
        rationale="Approve only the next synthetic held-out investigation.",
        reviewed_at=reviewed_at,
    )

    assert receipt.proposal_id == source.proposal_id
    assert receipt.proposal_digest == improvement_proposal_digest(source)
    assert receipt.reviewer_role == "owner"
    assert receipt.decision == "approve_investigation"
    assert receipt.execution_allowed is False


def test_proposal_digest_changes_when_reviewed_content_changes():
    source = proposal()
    changed = source.model_copy(
        update={"recommended_next_test": "Run a larger held-out synthetic set."}
    )

    assert improvement_proposal_digest(source) != improvement_proposal_digest(changed)


def test_review_receipt_is_immutable_and_rejects_extra_fields():
    receipt = record_improvement_review(
        proposal(),
        reviewer_subject="owner-1",
        decision="request_more_evidence",
        rationale="Increase the held-out sample before reconsideration.",
        reviewed_at=datetime.now(timezone.utc),
    )

    with pytest.raises(ValidationError):
        receipt.decision = "reject"

    with pytest.raises(ValidationError):
        type(receipt).model_validate(
            {
                **receipt.model_dump(mode="json"),
                "execute_now": True,
            }
        )


def test_review_requires_timezone_aware_timestamp_and_owner_role():
    source = proposal()
    with pytest.raises(ValidationError, match="timezone-aware"):
        record_improvement_review(
            source,
            reviewer_subject="owner-1",
            decision="reject",
            rationale="Insufficient evidence.",
            reviewed_at=datetime(2026, 12, 30),
        )

    with pytest.raises(ValidationError):
        type(record_improvement_review(
            source,
            reviewer_subject="owner-1",
            decision="reject",
            rationale="Insufficient evidence.",
            reviewed_at=datetime.now(timezone.utc),
        )).model_validate({
            "proposal_id": source.proposal_id,
            "proposal_digest": improvement_proposal_digest(source),
            "reviewer_subject": "owner-1",
            "reviewer_role": "admin",
            "decision": "reject",
            "rationale": "Insufficient evidence.",
            "reviewed_at": datetime.now(timezone.utc),
            "execution_allowed": False,
        })
