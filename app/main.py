from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.company import CompanyContext
from app.security.oidc import require_authenticated_operator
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
    dependencies=[Depends(require_authenticated_operator)],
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
