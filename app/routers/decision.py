from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_db
from app.schemas.decision import DecisionPlan, DecisionPlanRequest
from app.security.authorization import company_context_from_model, get_current_user, require_company_permission
from app.services.decision_engine import build_decision_plan

router = APIRouter(prefix="/api", tags=["decision-engine"])


@router.post("/decision-plan", response_model=DecisionPlan)
def create_decision_plan(
    payload: DecisionPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecisionPlan:
    """Return a tenant-authorized, deterministic plan; never execute its steps."""
    company, _membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=payload.company_id,
        permission="draft:generate",
    )
    company_context = company_context_from_model(company)
    return build_decision_plan(
        payload.customer_message,
        company_context.model_dump(),
    )
