from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


ShortBusinessText = Annotated[str, Field(min_length=1, max_length=300)]
FactKey = Annotated[str, Field(min_length=1, max_length=80)]
FactValue = Annotated[str, Field(max_length=500)]


class CompanyContext(BaseModel):
    """Operator-provided business facts used to ground employee drafts."""

    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=160)
    industry: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    services: list[ShortBusinessText] = Field(default_factory=list, max_length=30)
    service_area: str = Field(default="", max_length=500)
    business_hours: str = Field(default="", max_length=500)
    policies: list[ShortBusinessText] = Field(default_factory=list, max_length=30)
    confirmed_facts: dict[FactKey, FactValue] = Field(
        default_factory=dict,
        max_length=30,
    )
