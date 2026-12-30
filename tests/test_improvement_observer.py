from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.services.improvement_observer import ImprovementEvent, observe_repeated_failures


NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def event(*, outcome="failed", failure_code="grounding_missing", language="de", at=None, event_id=None):
    return ImprovementEvent(
        event_id=event_id or uuid4(),
        task_key="complaint_intake",
        language=language,
        algorithm_version="0.2.0",
        outcome=outcome,
        failure_code=failure_code if outcome == "failed" else None,
        occurred_at=at or NOW - timedelta(hours=1),
    )


def test_observer_reports_repeated_failures_with_minimized_evidence():
    events = [
        event(),
        event(),
        event(outcome="passed"),
    ]

    findings = observe_repeated_failures(events, now=NOW)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.task_key == "complaint_intake"
    assert finding.language == "de"
    assert finding.sample_size == 3
    assert finding.failure_count == 2
    assert finding.failure_rate == pytest.approx(2 / 3)
    assert len(finding.evidence_event_ids) == 2
    assert "held-out set" in finding.recommended_next_test


def test_observer_does_not_report_below_threshold():
    assert observe_repeated_failures([event(), event(outcome="passed")], now=NOW) == ()


def test_duplicate_event_ids_do_not_inflate_sample_or_failure_count():
    repeated = event()
    findings = observe_repeated_failures(
        [repeated, repeated, event(outcome="passed")],
        now=NOW,
    )
    assert findings == ()


def test_observer_ignores_events_outside_window_and_future_events():
    findings = observe_repeated_failures(
        [
            event(at=NOW - timedelta(days=31)),
            event(at=NOW + timedelta(minutes=1)),
            event(),
        ],
        now=NOW,
    )
    assert findings == ()


def test_observer_separates_languages_and_algorithm_versions():
    events = [
        event(language="de"),
        event(language="de"),
        event(language="pl"),
        event(language="pl"),
    ]
    assert observe_repeated_failures(events, now=NOW) == ()


def test_event_rejects_raw_or_unrecognized_fields():
    with pytest.raises(ValidationError):
        ImprovementEvent(
            event_id=uuid4(),
            task_key="complaint_intake",
            language="de",
            algorithm_version="0.2.0",
            outcome="failed",
            failure_code="grounding_missing",
            occurred_at=NOW,
            customer_message="raw personal content",
        )


def test_event_requires_normalized_failure_code_and_timezone():
    with pytest.raises(ValidationError):
        event(failure_code=None)
    with pytest.raises(ValidationError):
        ImprovementEvent(
            event_id=uuid4(),
            task_key="complaint_intake",
            language="de",
            algorithm_version="0.2.0",
            outcome="passed",
            occurred_at=datetime(2026, 12, 30, 12, 0),
        )


def test_observer_rejects_unbounded_or_invalid_thresholds():
    with pytest.raises(ValueError):
        observe_repeated_failures([], min_samples=0, now=NOW)
    with pytest.raises(ValueError):
        observe_repeated_failures([], min_samples=2, min_failures=3, now=NOW)


def test_observer_rejects_oversized_batches():
    with pytest.raises(ValueError):
        observe_repeated_failures([event()] * 10_001, now=NOW)
