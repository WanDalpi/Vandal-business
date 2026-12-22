from pydantic import BaseModel, ConfigDict, Field


class EmployeeDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    understanding: str = Field(
        description="A concise explanation of what the customer is asking, in the operator language."
    )
    suggested_reply: str = Field(
        description="A customer-ready draft in the requested reply language. It must not claim an action was completed."
    )
    operator_note: str = Field(
        description="Useful context or recommended next step for the human operator, in the operator language."
    )
    missing_information: list[str] = Field(
        description="Facts that must be confirmed before a reliable answer can be given, in the operator language."
    )
    risk_flags: list[str] = Field(
        description="Potential ambiguity, sensitive issue, or business risk requiring human attention, in the operator language."
    )
