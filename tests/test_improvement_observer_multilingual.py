from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.services.improvement_observer import ImprovementEvent, observe_repeated_failures


NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
SUPPORTED_LANGUAGES = ("pl", "de", "en", "tr", "ar", "uk")


def synthetic_event(index: int, language: str, outcome: str) -> ImprovementEvent:
    return ImprovementEvent(
        event_id=UUID(f"00000000-0000-4000-8000-{index:012d}"),
        task_key="complaint_intake",
        language=language,
        algorithm_version="0.2.0",
        outcome=outcome,
        failure_code="grounding_missing" if outcome == "failed" else None,
        occurred_at=NOW - timedelta(minutes=index),
    )


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_observer_reports_independent_multilingual_evidence(language: str) -> None:
    events = [
        synthetic_event(1, language, "failed"),
        synthetic_event(2, language, "failed"),
        synthetic_event(3, language, "passed"),
    ]

    findings = observe_repeated_failures(events, now=NOW)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.language == language
    assert finding.sample_size == 3
    assert finding.failure_count == 2
    assert finding.failure_rate == pytest.approx(2 / 3)
    assert len(finding.evidence_event_ids) == 2


def test_observer_never_combines_evidence_across_supported_languages() -> None:
    events = [
        synthetic_event(index * 10 + offset, language, outcome)
        for index, language in enumerate(SUPPORTED_LANGUAGES, start=1)
        for offset, outcome in enumerate(("failed", "failed", "passed"), start=1)
    ]

    findings = observe_repeated_failures(events, now=NOW)

    assert {finding.language for finding in findings} == set(SUPPORTED_LANGUAGES)
    assert len(findings) == len(SUPPORTED_LANGUAGES)
    assert all(finding.sample_size == 3 for finding in findings)
    assert all(finding.failure_count == 2 for finding in findings)


def test_observer_normalizes_language_case_without_cross_language_merging() -> None:
    events = [
        synthetic_event(101, "DE", "failed"),
        synthetic_event(102, "de", "failed"),
        synthetic_event(103, "de", "passed"),
        synthetic_event(104, "pl", "failed"),
    ]

    findings = observe_repeated_failures(events, now=NOW)

    assert len(findings) == 1
    assert findings[0].language == "de"
    assert findings[0].sample_size == 3
