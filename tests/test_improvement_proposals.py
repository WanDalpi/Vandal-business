from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.services.improvement_observer import ImprovementFinding
from app.services.improvement_proposals import build_improvement_proposals


def finding(*, language="de", failure_code="classification_mismatch"):
    return ImprovementFinding(
        task_key="customer_complaint",
        language=language,
        algorithm_version="decision-v1",
        failure_code=failure_code,
        sample_size=12,
        failure_count=4,
        failure_rate=4 / 12,
        evidence_event_ids=(uuid4(), uuid4(), uuid4(), uuid4()),
        uncertainty="Small synthetic sample; investigate, do not assume root cause.",
        recommended_next_test="Run a held-out synthetic set for this language.",
    )


def test_builds_non_executable_owner_review_proposal_with_evidence():
    source = finding()

    proposals = build_improvement_proposals([source])

    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal.status == "awaiting_owner_review"
    assert proposal.proposal_type == "investigation"
    assert proposal.scope == "synthetic_evaluation_only"
    assert proposal.external_cost == "none"
    assert proposal.requires_owner_approval is True
    assert proposal.execution_allowed is False
    assert proposal.evidence_event_ids == source.evidence_event_ids
    assert proposal.failure_rate == pytest.approx(1 / 3)


def test_deduplicates_same_finding_but_keeps_distinct_languages():
    german = finding(language="DE")
    english = finding(language="en")

    proposals = build_improvement_proposals([german, german, english])

    assert len(proposals) == 2
    assert [item.language for item in proposals] == ["de", "en"]


def test_proposal_limit_and_input_bounds_are_enforced():
    source = finding()
    proposals = build_improvement_proposals(
        [source, finding(language="en"), finding(language="pl")],
        max_proposals=2,
    )
    assert len(proposals) == 2

    with pytest.raises(ValueError, match="max_proposals"):
        build_improvement_proposals([source], max_proposals=0)

    with pytest.raises(ValueError, match="at most 10000"):
        build_improvement_proposals([source] * 10_001)


def test_empty_findings_produce_no_proposals():
    assert build_improvement_proposals([]) == ()


def test_rejects_inconsistent_failure_rate_and_duplicate_evidence():
    source = finding().model_copy(update={"failure_rate": 0.9})
    with pytest.raises(ValidationError, match="failure_rate"):
        build_improvement_proposals([source])

    source = finding()
    duplicate_ids = (source.evidence_event_ids[0],) * source.failure_count
    source = source.model_copy(update={"evidence_event_ids": duplicate_ids})
    with pytest.raises(ValidationError, match="unique"):
        build_improvement_proposals([source])
