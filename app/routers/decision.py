from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, BusinessMemoryFact, DecisionRun, User
from app.db.session import get_db
from app.schemas.decision import (
    DecisionKnowledgeSource,
    DecisionMemoryFact,
    DecisionPlan,
    DecisionPlanRequest,
    DecisionProcessHistory,
    DecisionQualityReview,
    DecisionRunReview,
    DecisionRunSummary,
)
from app.security.authorization import (
    company_context_from_model,
    get_current_user,
    require_company_permission,
)
from app.services.decision_engine import build_decision_plan
from app.services.decision_quality import review_decision_plan
from app.services.knowledge import (
    KnowledgeProviderError,
    KnowledgeProviderNotConfigured,
    retrieve_knowledge,
)

router = APIRouter(prefix="/api", tags=["decision-engine"])
DECISION_RETENTION_DAYS = 30


def _run_summary(run: DecisionRun) -> DecisionRunSummary:
    return DecisionRunSummary(
        run_id=str(run.id),
        task_type=run.task_type,
        confidence=float(run.confidence),
        procedure_code=run.procedure_code,
        status=run.status,
        plan_snapshot=run.plan_data,
        operator_decision=run.operator_decision,
        reviewed_by_user_id=str(run.reviewed_by_user_id) if run.reviewed_by_user_id else None,
        reviewed_at=run.reviewed_at,
        created_at=run.created_at,
        expires_at=run.expires_at,
        quality_review=DecisionQualityReview.model_validate(run.quality_data),
    )


@router.post("/decision-plan", response_model=DecisionPlan)
def create_decision_plan(
    payload: DecisionPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecisionPlan:
    """Create an evidence-grounded advisory plan and persist its review state."""
    company, membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=payload.company_id,
        permission="draft:generate",
    )
    now = datetime.now(timezone.utc)
    company_context = company_context_from_model(company)
    plan = build_decision_plan(payload.customer_message, company_context.model_dump())

    # Knowledge retrieval is tenant-scoped and only returns active document versions.
    knowledge_status = "empty"
    knowledge_sources: list[DecisionKnowledgeSource] = []
    try:
        hits = retrieve_knowledge(
            db,
            company_id=company.id,
            query=payload.customer_message,
            limit=5,
        )
        knowledge_sources = [
            DecisionKnowledgeSource(
                document_id=hit.document_id,
                title=hit.title,
                excerpt=hit.excerpt,
                similarity=hit.similarity,
                chunk_index=hit.chunk_index,
                retrieval_method=hit.retrieval_method,
            )
            for hit in hits
        ]
        knowledge_status = "available" if hits else "empty"
    except KnowledgeProviderNotConfigured:
        knowledge_status = "not_configured"
    except KnowledgeProviderError:
        knowledge_status = "unavailable"
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Company knowledge could not be retrieved safely.",
        ) from None

    try:
        approved_facts = db.scalars(
            select(BusinessMemoryFact)
            .where(
                BusinessMemoryFact.company_id == company.id,
                BusinessMemoryFact.status == "approved",
                BusinessMemoryFact.expires_at > now,
                BusinessMemoryFact.valid_from <= now,
                (BusinessMemoryFact.valid_until.is_(None) | (BusinessMemoryFact.valid_until > now)),
            )
            .order_by(BusinessMemoryFact.reviewed_at.desc())
            .limit(10)
        ).all()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Approved company memory is temporarily unavailable.",
        ) from None
    plan.approved_memory_facts = [
        DecisionMemoryFact(
            fact_id=str(fact.id),
            fact_text=fact.fact_text,
            category=fact.category,
            confidence=float(fact.confidence),
        )
        for fact in approved_facts
    ]

    history_query = (
        select(DecisionRun)
        .where(
            DecisionRun.company_id == company.id,
            DecisionRun.status == "approved",
            DecisionRun.expires_at > now,
        )
        .order_by(DecisionRun.reviewed_at.desc(), DecisionRun.created_at.desc())
        .limit(10)
    )
    if membership.role == "employee":
        history_query = history_query.where(DecisionRun.created_by_user_id == current_user.id)
    try:
        previous_runs = db.scalars(history_query).all()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Approved process history is temporarily unavailable.",
        ) from None
    plan.approved_process_history = [
        DecisionProcessHistory(
            run_id=str(run.id),
            task_type=run.task_type,
            procedure_code=run.procedure_code,
            status=run.status,
            reviewed_at=run.reviewed_at,
        )
        for run in previous_runs
    ]
    plan.knowledge_sources = knowledge_sources
    plan.knowledge_status = knowledge_status

    quality = review_decision_plan(plan, knowledge_sources)
    plan.quality_review = quality
    plan.requires_human_approval = True
    plan.external_actions_allowed = False

    run = DecisionRun(
        id=uuid4(),
        company_id=company.id,
        created_by_user_id=current_user.id,
        task_type=plan.task_type.value,
        confidence=plan.confidence,
        procedure_code=plan.procedure_code,
        plan_data=plan.model_dump(mode="json", exclude={"decision_run_id"}),
        quality_data=quality.model_dump(mode="json"),
        status="pending_review",
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=DECISION_RETENTION_DAYS),
    )
    db.add(run)
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="decision.plan_created",
            target_type="decision_run",
            target_id=str(run.id),
            details={
                "task_type": plan.task_type.value,
                "procedure_code": plan.procedure_code,
                "quality_passed": quality.passed,
                "knowledge_status": knowledge_status,
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Decision plan could not be saved.",
        ) from None

    plan.decision_run_id = str(run.id)
    plan.status = run.status
    return plan


@router.get("/companies/{company_id}/decision-runs", response_model=list[DecisionRunSummary])
def list_decision_runs(
    company_id: UUID,
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="draft:generate"
    )
    now = datetime.now(timezone.utc)
    filters = [DecisionRun.company_id == company.id, DecisionRun.expires_at > now]
    if membership.role == "employee":
        filters.append(DecisionRun.created_by_user_id == current_user.id)
    runs = db.scalars(
        select(DecisionRun)
        .where(*filters)
        .order_by(DecisionRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_run_summary(run) for run in runs]


@router.post(
    "/companies/{company_id}/decision-runs/{run_id}/review",
    response_model=DecisionRunSummary,
)
def review_decision_run(
    company_id: UUID,
    run_id: UUID,
    decision: DecisionRunReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="decision:review"
    )
    run = db.scalar(
        select(DecisionRun).where(
            DecisionRun.id == run_id,
            DecisionRun.company_id == company.id,
            DecisionRun.expires_at > datetime.now(timezone.utc),
        ).with_for_update()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Decision run not found.")
    if run.status != "pending_review":
        raise HTTPException(status_code=409, detail="Only pending decision runs can be reviewed.")

    now = datetime.now(timezone.utc)
    run.status = decision.status
    run.operator_decision = decision.operator_decision.strip() if decision.operator_decision else None
    run.reviewed_by_user_id = current_user.id
    run.reviewed_at = now
    run.updated_at = now
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type=f"decision.plan_{decision.status}",
            target_type="decision_run",
            target_id=str(run.id),
            details={"task_type": run.task_type, "procedure_code": run.procedure_code},
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Decision review could not be saved.") from None
    return _run_summary(run)
