from enum import Enum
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
    requires_human_approval: bool = True
    external_actions_allowed: bool = False
    algorithm_version: str = "0.1.0"
