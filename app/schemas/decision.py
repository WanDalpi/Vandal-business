from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskType(str, Enum):
    COMPLAINT = "complaint"
    INQUIRY = "inquiry"
    ORDER = "order"
    DOCUMENT = "document"
    EMPLOYEE_ISSUE = "employee_issue"
    APPOINTMENT = "appointment"
    OTHER = "other"


class DecisionPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_message: str = Field(min_length=1, max_length=12000)
    company_id: UUID | None = None


class DecisionStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    description: str


class DecisionKnowledgeSource(BaseModel):
    document_id: str
    title: str
    excerpt: str
    similarity: float
    chunk_index: int
    retrieval_method: Literal["semantic", "keyword"] = "semantic"


class DecisionMemoryFact(BaseModel):
    fact_id: str
    fact_text: str
    category: str
    confidence: float


class DecisionProcessHistory(BaseModel):
    run_id: str
    task_type: str
    procedure_code: str
    status: str
    reviewed_at: datetime | None = None


class DecisionQualityReview(BaseModel):
    algorithm_version: str = "0.1.0"
    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DecisionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: TaskType
    confidence: float = Field(ge=0.0, le=1.0)
    classification_method: str = "deterministic_rules"
    matched_signals: list[str] = Field(default_factory=list)
    known_company_context: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    procedure_code: str
    steps: list[DecisionStep] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    knowledge_sources: list[DecisionKnowledgeSource] = Field(default_factory=list)
    approved_memory_facts: list[DecisionMemoryFact] = Field(default_factory=list)
    approved_process_history: list[DecisionProcessHistory] = Field(default_factory=list)
    knowledge_status: Literal["available", "empty", "not_configured", "unavailable"] = "empty"
    quality_review: DecisionQualityReview | None = None
    decision_run_id: str | None = None
    status: str = "pending_review"
    requires_human_approval: bool = True
    external_actions_allowed: bool = False
    algorithm_version: str = "0.2.0"


class DecisionRunReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected", "needs_info"]
    operator_decision: str | None = Field(default=None, max_length=1000)


class DecisionRunSummary(BaseModel):
    run_id: str
    task_type: str
    confidence: float
    procedure_code: str
    status: str
    plan_snapshot: dict
    operator_decision: str | None = None
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    expires_at: datetime
    quality_review: DecisionQualityReview
