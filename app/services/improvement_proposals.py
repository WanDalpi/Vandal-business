"""Evidence-bound improvement proposals derived from synthetic findings.

Proposals are review artifacts only. This module does not approve, persist,
schedule, implement, or execute any proposed work.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.improvement_observer import ImprovementFinding


class ImprovementProposal(BaseModel):
    """A bounded investigation proposal awaiting an owner's decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID
    proposal_type: Literal["investigation"]
    status: Literal["awaiting_owner_review"]
    task_key: str = Field(min_length=1, max_length=80)
    language: str = Field(min_length=2, max_length=20)
    algorithm_version: str = Field(min_length=1, max_length=40)
    failure_code: str = Field(min_length=1, max_length=80)
    sample_size: int = Field(ge=1)
    failure_count: int = Field(ge=1)
    failure_rate: float = Field(ge=0.0, le=1.0)
    evidence_event_ids: tuple[UUID, ...] = Field(min_length=1, max_length=10_000)
    uncertainty: str = Field(min_length=1, max_length=240)
    recommended_next_test: str = Field(min_length=1, max_length=300)
    scope: Literal["synthetic_evaluation_only"] = "synthetic_evaluation_only"
    external_cost: Literal["none"] = "none"
    requires_owner_approval: Literal[True] = True
    execution_allowed: Literal[False] = False

    @model_validator(mode="after")
    def validate_evidence_consistency(self) -> "ImprovementProposal":
        if self.failure_count > self.sample_size:
            raise ValueError("failure_count cannot exceed sample_size")
        if len(self.evidence_event_ids) != self.failure_count:
            raise ValueError("evidence IDs must match the failure count")
        expected_rate = self.failure_count / self.sample_size
        if abs(self.failure_rate - expected_rate) > 1e-9:
            raise ValueError("failure_rate must match failure_count / sample_size")
        if len(set(self.evidence_event_ids)) != len(self.evidence_event_ids):
            raise ValueError("evidence event IDs must be unique")
        return self


def build_improvement_proposals(
    findings: tuple[ImprovementFinding, ...] | list[ImprovementFinding],
    *,
    max_proposals: int = 100,
) -> tuple[ImprovementProposal, ...]:
    """Convert bounded synthetic findings into non-executable review proposals."""
    if not 1 <= max_proposals <= 100:
        raise ValueError("max_proposals must be between 1 and 100")
    if len(findings) > 10_000:
        raise ValueError("at most 10000 findings may be converted")

    proposals: list[ImprovementProposal] = []
    seen: set[tuple[str, str, str, str]] = set()
    for finding in findings:
        key = (
            finding.task_key,
            finding.language.lower(),
            finding.algorithm_version,
            finding.failure_code,
        )
        if key in seen:
            continue
        seen.add(key)
        if len(proposals) >= max_proposals:
            break
        proposals.append(
            ImprovementProposal(
                proposal_id=uuid4(),
                proposal_type="investigation",
                status="awaiting_owner_review",
                task_key=finding.task_key,
                language=finding.language.lower(),
                algorithm_version=finding.algorithm_version,
                failure_code=finding.failure_code,
                sample_size=finding.sample_size,
                failure_count=finding.failure_count,
                failure_rate=finding.failure_rate,
                evidence_event_ids=finding.evidence_event_ids,
                uncertainty=finding.uncertainty,
                recommended_next_test=finding.recommended_next_test,
            )
        )
    return tuple(proposals)
