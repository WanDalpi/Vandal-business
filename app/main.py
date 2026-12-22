import os
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.company import CompanyContext
from app.services.employee import (
    EmployeeGenerationError,
    MissingAPIKeyError,
    create_employee_draft,
)

app = FastAPI(
    title="VANDAL BUSINESS API",
    description="API foundation for a multilingual digital business employee.",
    version="0.4.0",
)


class DraftReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_message: str = Field(min_length=1, max_length=12000)
    customer_language: str = Field(default="auto", max_length=20)
    reply_language: str = Field(default="de", max_length=20)
    operator_language: str = Field(default="pl", max_length=20)
    company_context: CompanyContext | None = None


class DraftReplyResponse(BaseModel):
    understanding: str
    suggested_reply: str
    operator_note: str
    missing_information: list[str]
    risk_flags: list[str]
    requires_human_approval: bool = True
    sent: bool = False


def require_operator_key(
    supplied_key: str | None = Header(default=None, alias="X-Vandal-API-Key"),
) -> None:
    """Fail closed unless a configured operator key matches in constant time."""
    expected_key = os.getenv("VANDAL_API_KEY")
    if (
        not expected_key
        or len(expected_key) < 32
        or not expected_key.isascii()
    ):
        raise HTTPException(
            status_code=503,
            detail="Operator authentication is not configured securely.",
        )
    if not supplied_key or not supplied_key.isascii():
        raise HTTPException(status_code=401, detail="Invalid or missing operator credentials.")
    if not secrets.compare_digest(
        supplied_key.encode("ascii"),
        expected_key.encode("ascii"),
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing operator credentials.")


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def health_check():
    return {
        "project": "VANDAL BUSINESS",
        "employee": "VANDAL",
        "status": "running",
        "version": "0.4.0",
    }


@app.post(
    "/api/draft-reply",
    response_model=DraftReplyResponse,
    dependencies=[Depends(require_operator_key)],
)
def draft_reply(payload: DraftReplyRequest):
    try:
        draft = create_employee_draft(
            customer_message=payload.customer_message,
            customer_language=payload.customer_language,
            reply_language=payload.reply_language,
            operator_language=payload.operator_language,
            company_context=payload.company_context,
        )
    except MissingAPIKeyError:
        raise HTTPException(
            status_code=503,
            detail="AI provider is not configured.",
        ) from None
    except EmployeeGenerationError:
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely prepare a draft. Please try again.",
        ) from None

    return DraftReplyResponse(
        **draft.model_dump(),
        requires_human_approval=True,
        sent=False,
    )
