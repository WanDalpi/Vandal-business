from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, KnowledgeChunk, KnowledgeDocument, User
from app.db.session import get_db
from app.schemas.knowledge import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentCreated,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
)
from app.security.authorization import get_current_user, require_company_permission
from app.services.knowledge import (
    KnowledgeProviderError,
    KnowledgeProviderNotConfigured,
    retrieve_knowledge,
    split_text,
)

router = APIRouter()


@router.post(
    "/api/companies/{company_id}/knowledge/documents",
    response_model=KnowledgeDocumentCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_knowledge_document(
    company_id: UUID,
    payload: KnowledgeDocumentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="knowledge:manage",
    )
    if not payload.title.strip():
        raise HTTPException(status_code=422, detail="A document title is required.")
    try:
        chunks = split_text(payload.content)
    except ValueError:
        raise HTTPException(status_code=413, detail="Knowledge document is too large to process.") from None
    if not chunks:
        raise HTTPException(status_code=422, detail="Knowledge document contains no usable text.")

    try:
        vectors = embed_texts(chunks)
    except KnowledgeProviderNotConfigured:
        raise HTTPException(status_code=503, detail="Knowledge embedding is not configured.") from None
    except KnowledgeProviderError:
        raise HTTPException(
            status_code=502,
            detail="Knowledge embedding could not be completed. No document was stored.",
        ) from None

    document = KnowledgeDocument(
        id=uuid4(),
        company_id=company.id,
        created_by_user_id=current_user.id,
        title=payload.title.strip(),
        source_type="manual_text",
        status="active",
    )
    db.add(document)
    try:
        db.flush()
        db.add_all(
            [
                KnowledgeChunk(
                    company_id=company.id,
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    language=payload.language,
                    embedding=vector,
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ]
        )
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="knowledge.document.created",
                target_type="knowledge_document",
                target_id=str(document.id),
                details={"chunks_created": len(chunks), "source_type": "manual_text"},
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Knowledge document could not be stored.",
        ) from None

    return KnowledgeDocumentCreated(
        document_id=str(document.id),
        title=document.title,
        chunks_created=len(chunks),
        status=document.status,
    )


@router.post(
    "/api/companies/{company_id}/knowledge/search",
    response_model=list[KnowledgeSearchHit],
)
def search_company_knowledge(
    company_id: UUID,
    payload: KnowledgeSearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="knowledge:read",
    )
    try:
        return retrieve_knowledge(
            db,
            company_id=company.id,
            query=payload.query,
            limit=payload.limit,
        )
    except KnowledgeProviderNotConfigured:
        raise HTTPException(status_code=503, detail="Knowledge search is not configured.") from None
    except KnowledgeProviderError:
        raise HTTPException(
            status_code=502,
            detail="Knowledge search is temporarily unavailable.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Knowledge search is temporarily unavailable.",
        ) from None

        KnowledgeSearchHit(
            document_id=str(document.id),
            title=document.title,
            excerpt=chunk.content,
            similarity=round(1.0 - float(distance_value), 4),
            chunk_index=chunk.chunk_index,
        )
        for chunk, document, distance_value in rows
    ]
