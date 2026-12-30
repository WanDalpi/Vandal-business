"""Read-only observer for minimized synthetic evaluation events.

This first slice deliberately has no database, network, tool, or mutation access.
It accepts structured evaluation metadata only; raw prompts and customer content
are not part of the event contract.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ImprovementEvent(BaseModel):
    """Minimized, synthetic evaluation evidence for observer analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    source: Literal["synthetic_eval"] = "synthetic_eval"
    task_key: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    language: str = Field(min_length=2, max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    algorithm_version: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.+-]*$")
    outcome: Literal["passed", "failed"]
    failure_code: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    occurred_at: datetime

    @model_validator(mode="after")
    def validate_failure_metadata(self) -> "ImprovementEvent":
        if self.outcome == "failed" and self.failure_code is None:
            raise ValueError("failed events require a normalized failure_code")
        if self.outcome == "passed" and self.failure_code is not None:
            raise ValueError("passed events must not include a failure_code")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        return self


class ImprovementFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_key: str
    language: str
    algorithm_version: str
    failure_code: str
    sample_size: int = Field(ge=1)
    failure_count: int = Field(ge=1)
    failure_rate: float = Field(ge=0.0, le=1.0)
    evidence_event_ids: tuple[UUID, ...]
    uncertainty: str
    recommended_next_test: str


def observe_repeated_failures(
    events: list[ImprovementEvent],
    *,
    min_samples: int = 3,
    min_failures: int = 2,
    now: datetime | None = None,
    window_days: int = 30,
) -> tuple[ImprovementFinding, ...]:
    """Report repeated synthetic-evaluation failures; never changes system state."""
    if len(events) > 10_000:
        raise ValueError("at most 10000 events may be analyzed per observation")
    if not 1 <= min_samples <= 10_000:
        raise ValueError("min_samples must be between 1 and 10000")
    if not 1 <= min_failures <= min_samples:
        raise ValueError("min_failures must be between 1 and min_samples")
    if not 1 <= window_days <= 365:
        raise ValueError("window_days must be between 1 and 365")
    reference_time = now or datetime.now(timezone.utc)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    # Duplicate IDs are ignored so a replay cannot inflate evidence counts.
    unique: dict[UUID, ImprovementEvent] = {}
    for event in events:
        unique.setdefault(event.event_id, event)

    cutoff = reference_time.timestamp() - window_days * 86400
    groups: dict[tuple[str, str, str, str], list[ImprovementEvent]] = defaultdict(list)
    for event in unique.values():
        if event.source != "synthetic_eval" or event.occurred_at.timestamp() < cutoff:
            continue
        if event.occurred_at > reference_time:
            continue
        if event.outcome != "failed" or event.failure_code is None:
            continue
        key = (event.task_key, event.language.lower(), event.algorithm_version, event.failure_code)
        groups[key].append(event)

    findings: list[ImprovementFinding] = []
    for (task_key, language, version, failure_code), failures in sorted(groups.items()):
        # Denominator includes all events for this task/language/version in window.
        sample_size = sum(
            1 for event in unique.values()
            if event.task_key == task_key
            and event.language.lower() == language
            and event.algorithm_version == version
            and cutoff <= event.occurred_at.timestamp() <= reference_time.timestamp()
        )
        failure_count = len(failures)
        if sample_size < min_samples or failure_count < min_failures:
            continue
        findings.append(
            ImprovementFinding(
                task_key=task_key,
                language=language,
                algorithm_version=version,
                failure_code=failure_code,
                sample_size=sample_size,
                failure_count=failure_count,
                failure_rate=round(failure_count / sample_size, 4),
                evidence_event_ids=tuple(sorted((event.event_id for event in failures), key=str)),
                uncertainty=(
                    "Small sample: treat as a signal for investigation, not proof of a defect."
                    if sample_size < 30
                    else "Observed evaluation pattern; validate against a held-out set before changing behavior."
                ),
                recommended_next_test=(
                    f"Re-run the '{task_key}' synthetic evaluation in {language} on a held-out set "
                    f"for failure code '{failure_code}' before proposing any change."
                ),
            )
        )
    return tuple(findings)
