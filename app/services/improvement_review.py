"""Owner-review receipts for evidence-bound improvement proposals.

This is a validation contract only: it does not authenticate the reviewer,
persist decisions, activate proposals, or authorize code execution.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.improvement_proposals import ImprovementProposal


ReviewChoice = Literal["approve_investigation", "reject", "request_more_evidence"]


def improvement_proposal_digest(proposal: ImprovementProposal) -> str:
    """Return a stable SHA-256 digest binding a review to exact proposal content."""
    payload = json.dumps(
        proposal.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class ImprovementReviewDecision(BaseModel):
    """Immutable owner-review receipt; never an execution or release permission."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID
    proposal_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer_subject: str = Field(min_length=1, max_length=255)
    reviewer_role: Literal["owner"]
    decision: ReviewChoice
    rationale: str = Field(min_length=1, max_length=1000)
    reviewed_at: datetime
    execution_allowed: Literal[False] = False

    @model_validator(mode="after")
    def validate_review_timestamp(self) -> "ImprovementReviewDecision":
        if self.reviewed_at.tzinfo is None or self.reviewed_at.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return self


def record_improvement_review(
    proposal: ImprovementProposal,
    *,
    reviewer_subject: str,
    decision: ReviewChoice,
    rationale: str,
    reviewed_at: datetime,
) -> ImprovementReviewDecision:
    """Create an in-memory receipt bound to one exact proposal version.

    The caller must authenticate the subject and enforce owner authorization
    before calling this function. The receipt does not change proposal state.
    """
    return ImprovementReviewDecision(
        proposal_id=proposal.proposal_id,
        proposal_digest=improvement_proposal_digest(proposal),
        reviewer_subject=reviewer_subject,
        reviewer_role="owner",
        decision=decision,
        rationale=rationale,
        reviewed_at=reviewed_at,
        execution_allowed=False,
    )
