import asyncio
import hashlib
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentFile, KnowledgeDocumentVersion, User, utc_now
from app.db.session import get_db
from app.schemas.knowledge import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentCreated,
    KnowledgeDocumentSummary,
    KnowledgeDocumentUpdate,
    KnowledgeDocumentVersionCreate,
    KnowledgeDocumentVersionSummary,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
)
from app.security.authorization import get_current_user, require_company_permission
from app.services.document_upload import (
    MAX_UPLOAD_BYTES,
    MalwareDetected,
    MalwareScannerUnavailable,
    UploadValidationError,
    scan_with_clamav,
    validate_and_extract,
)
from app.services.knowledge import (
    CHUNK_OVERLAP,
    keyword_only_enabled,
    KnowledgeProviderError,
    KnowledgeProviderNotConfigured,
    embed_texts,
    retrieve_knowledge,
    split_text,
)

router = APIRouter()


def _embed_texts_or_none(texts: list[str]) -> list[list[float] | None]:
    """Use semantic vectors when configured; otherwise keep text keyword-searchable."""
    if keyword_only_enabled():
        return [None for _ in texts]
    try:
        return embed_texts(texts)
    except KnowledgeProviderNotConfigured:
        return [None for _ in texts]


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
        vectors = _embed_texts_or_none(chunks)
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
        current_version_number=1,
    )
    db.add(document)
    try:
        db.flush()
        db.add(
            KnowledgeDocumentVersion(
                id=uuid4(),
                company_id=company.id,
                document_id=document.id,
                version_number=1,
                title=document.title,
                source_type="manual_text",
                language=payload.language,
                content_text=payload.content,
                content_sha256=hashlib.sha256(payload.content.encode("utf-8")).hexdigest(),
                created_by_user_id=current_user.id,
                change_note="Initial version",
            )
        )
        db.flush()
        db.add_all(
            [
                KnowledgeChunk(
                    company_id=company.id,
                    document_id=document.id,
                    version_number=1,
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
                details={
                    "chunks_created": len(chunks),
                    "source_type": "manual_text",
                    "version_number": 1,
                    "embedding_mode": (
                        "keyword_fallback" if any(vector is None for vector in vectors) else "semantic"
                    ),
                },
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
        current_version_number=document.current_version_number,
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



def _knowledge_document_summary(document: KnowledgeDocument, chunk_count: int) -> KnowledgeDocumentSummary:
    return KnowledgeDocumentSummary(
        document_id=str(document.id),
        title=document.title,
        source_type=document.source_type,
        status=document.status,
        created_by_user_id=str(document.created_by_user_id),
        created_at=document.created_at,
        updated_at=document.updated_at,
        archived_at=document.archived_at,
        archived_by_user_id=(
            str(document.archived_by_user_id) if document.archived_by_user_id else None
        ),
        chunk_count=int(chunk_count),
        current_version_number=document.current_version_number,
    )


@router.get(
    "/api/companies/{company_id}/knowledge/documents",
    response_model=list[KnowledgeDocumentSummary],
)
def list_company_knowledge_documents(
    company_id: UUID,
    status_filter: Literal["active", "archived", "all"] = Query(default="active", alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:read"
    )
    if membership.role == "employee" and status_filter != "active":
        raise HTTPException(status_code=403, detail="Archived knowledge is restricted to company administrators.")

    statement = (
        select(KnowledgeDocument, func.count(KnowledgeChunk.id).label("chunk_count"))
        .outerjoin(
            KnowledgeChunk,
            (KnowledgeChunk.document_id == KnowledgeDocument.id)
            & (KnowledgeChunk.version_number == KnowledgeDocument.current_version_number),
        )
        .where(KnowledgeDocument.company_id == company.id)
    )
    if status_filter != "all":
        statement = statement.where(KnowledgeDocument.status == status_filter)
    try:
        rows = db.execute(
            statement.group_by(KnowledgeDocument.id)
            .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Knowledge documents are temporarily unavailable.") from None
    return [_knowledge_document_summary(document, count) for document, count in rows]


@router.get(
    "/api/companies/{company_id}/knowledge/documents/{document_id}",
    response_model=KnowledgeDocumentSummary,
)
def read_company_knowledge_document(
    company_id: UUID,
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:read"
    )
    try:
        document = db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.company_id == company.id,
            )
        )
        if document is None or (document.status == "archived" and membership.role == "employee"):
            raise HTTPException(status_code=404, detail="Knowledge document not found.")
        chunk_count = db.scalar(
            select(func.count()).select_from(KnowledgeChunk).where(
                KnowledgeChunk.document_id == document.id,
                KnowledgeChunk.company_id == company.id,
                KnowledgeChunk.version_number == document.current_version_number,
            )
        ) or 0
        return _knowledge_document_summary(document, chunk_count)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Knowledge document is temporarily unavailable.") from None


@router.patch(
    "/api/companies/{company_id}/knowledge/documents/{document_id}",
    response_model=KnowledgeDocumentSummary,
)
def update_company_knowledge_document(
    company_id: UUID,
    document_id: UUID,
    payload: KnowledgeDocumentUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="A document title is required.")
    try:
        document = db.scalar(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id, KnowledgeDocument.company_id == company.id)
            .with_for_update()
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Knowledge document not found.")
        if document.title != title:
            document.title = title
            document.updated_at = utc_now()
            db.add(
                AuditEvent(
                    company_id=company.id,
                    actor_user_id=current_user.id,
                    event_type="knowledge.document.metadata_updated",
                    target_type="knowledge_document",
                    target_id=str(document.id),
                    details={"changed_fields": ["title"]},
                )
            )
        chunk_count = db.scalar(
            select(func.count()).select_from(KnowledgeChunk).where(
                KnowledgeChunk.document_id == document.id,
                KnowledgeChunk.company_id == company.id,
                KnowledgeChunk.version_number == document.current_version_number,
            )
        ) or 0
        db.commit()
        return _knowledge_document_summary(document, chunk_count)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Knowledge document could not be updated.") from None


def _transition_knowledge_document(
    *,
    company_id: UUID,
    document_id: UUID,
    current_user: User,
    db: Session,
    target_status: Literal["active", "archived"],
) -> KnowledgeDocumentSummary:
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    try:
        document = db.scalar(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id, KnowledgeDocument.company_id == company.id)
            .with_for_update()
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Knowledge document not found.")
        if document.status == target_status:
            raise HTTPException(status_code=409, detail=f"Knowledge document is already {target_status}.")
        previous_status = document.status
        changed_at = utc_now()
        document.status = target_status
        document.updated_at = changed_at
        document.archived_at = changed_at if target_status == "archived" else None
        document.archived_by_user_id = current_user.id if target_status == "archived" else None
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type=("knowledge.document.archived" if target_status == "archived" else "knowledge.document.restored"),
                target_type="knowledge_document",
                target_id=str(document.id),
                details={"previous_status": previous_status, "new_status": target_status},
            )
        )
        chunk_count = db.scalar(
            select(func.count()).select_from(KnowledgeChunk).where(
                KnowledgeChunk.document_id == document.id,
                KnowledgeChunk.company_id == company.id,
                KnowledgeChunk.version_number == document.current_version_number,
            )
        ) or 0
        db.commit()
        return _knowledge_document_summary(document, chunk_count)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Knowledge document status could not be changed.") from None


@router.post(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/archive",
    response_model=KnowledgeDocumentSummary,
)
def archive_company_knowledge_document(
    company_id: UUID,
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _transition_knowledge_document(
        company_id=company_id, document_id=document_id, current_user=current_user,
        db=db, target_status="archived",
    )


@router.post(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/restore",
    response_model=KnowledgeDocumentSummary,
)
def restore_company_knowledge_document(
    company_id: UUID,
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _transition_knowledge_document(
        company_id=company_id, document_id=document_id, current_user=current_user,
        db=db, target_status="active",
    )


def _knowledge_version_summary(
    version: KnowledgeDocumentVersion,
    current_version_number: int,
) -> KnowledgeDocumentVersionSummary:
    return KnowledgeDocumentVersionSummary(
        document_id=str(version.document_id),
        version_number=version.version_number,
        title=version.title,
        source_type=version.source_type,
        language=version.language,
        content_sha256=version.content_sha256,
        created_by_user_id=str(version.created_by_user_id),
        created_at=version.created_at,
        change_note=version.change_note,
        is_current=version.version_number == current_version_number,
        original_filename=version.original_filename,
        media_type=version.media_type,
        file_size_bytes=version.file_size_bytes,
        file_sha256=version.file_sha256,
    )


def _reconstruct_knowledge_content(chunks: list[KnowledgeChunk]) -> str:
    if not chunks:
        raise HTTPException(status_code=409, detail="The requested legacy version has no retained chunks.")
    content = chunks[0].content
    for chunk in chunks[1:]:
        overlap = 0
        maximum = min(CHUNK_OVERLAP, len(content), len(chunk.content))
        for candidate in range(maximum, 0, -1):
            if content.endswith(chunk.content[:candidate]):
                overlap = candidate
                break
        content += chunk.content[overlap:]
    return content


def _store_knowledge_document_version(
    *,
    document: KnowledgeDocument,
    company_id: UUID,
    current_user: User,
    db: Session,
    title: str,
    content: str,
    language: str,
    change_note: str | None,
    event_type: str,
    source_version_number: int | None = None,
    source_type: str = "manual_text",
    file_metadata: dict | None = None,
    file_bytes: bytes | None = None,
    precomputed_vectors: list[list[float] | None] | None = None,
) -> KnowledgeDocumentVersionSummary:
    try:
        chunks = split_text(content)
    except ValueError:
        db.rollback()
        raise HTTPException(status_code=413, detail="Knowledge document is too large to process.") from None
    if not chunks:
        db.rollback()
        raise HTTPException(status_code=422, detail="Knowledge document contains no usable text.")
    try:
        vectors = precomputed_vectors if precomputed_vectors is not None else _embed_texts_or_none(chunks)
        if len(vectors) != len(chunks):
            raise KnowledgeProviderError("Embedding count did not match chunk count.")
    except KnowledgeProviderError:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Knowledge embedding could not be completed. No version was stored.",
        ) from None

    version_number = document.current_version_number + 1
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    version = KnowledgeDocumentVersion(
        id=uuid4(),
        company_id=company_id,
        document_id=document.id,
        version_number=version_number,
        title=title,
        source_type=source_type,
        language=language,
        content_text=content,
        content_sha256=content_hash,
        created_by_user_id=current_user.id,
        change_note=change_note,
        original_filename=file_metadata["original_filename"] if file_metadata else None,
        media_type=file_metadata["media_type"] if file_metadata else None,
        file_size_bytes=file_metadata["file_size_bytes"] if file_metadata else None,
        file_sha256=file_metadata["file_sha256"] if file_metadata else None,
    )
    try:
        db.add(version)
        db.flush()
        if file_bytes is not None:
            db.add(
                KnowledgeDocumentFile(
                    id=uuid4(),
                    company_id=company_id,
                    document_id=document.id,
                    version_number=version_number,
                    content=file_bytes,
                )
            )
            db.flush()
        document.current_version_number = version_number
        document.title = title
        document.updated_at = utc_now()
        db.flush()
        db.add_all(
            [
                KnowledgeChunk(
                    company_id=company_id,
                    document_id=document.id,
                    version_number=version_number,
                    chunk_index=index,
                    content=chunk,
                    language=language,
                    embedding=vector,
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ]
        )
        details = {
            "version_number": version_number,
            "content_sha256": content_hash,
            "embedding_mode": (
                "keyword_fallback" if any(vector is None for vector in vectors) else "semantic"
            ),
        }
        if source_version_number is not None:
            details["source_version_number"] = source_version_number
        db.add(
            AuditEvent(
                company_id=company_id,
                actor_user_id=current_user.id,
                event_type=event_type,
                target_type="knowledge_document",
                target_id=str(document.id),
                details=details,
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Knowledge document version could not be stored.") from None
    return _knowledge_version_summary(version, document.current_version_number)


@router.get(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/versions",
    response_model=list[KnowledgeDocumentVersionSummary],
)
def list_knowledge_document_versions(
    company_id: UUID,
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:read"
    )
    document = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.company_id == company.id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    statement = select(KnowledgeDocumentVersion).where(
        KnowledgeDocumentVersion.document_id == document.id,
        KnowledgeDocumentVersion.company_id == company.id,
    )
    if membership.role == "employee":
        statement = statement.where(
            KnowledgeDocumentVersion.version_number == document.current_version_number
        )
    try:
        versions = db.scalars(statement.order_by(KnowledgeDocumentVersion.version_number.desc())).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Knowledge version history is temporarily unavailable.") from None
    return [_knowledge_version_summary(version, document.current_version_number) for version in versions]


@router.post(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/versions",
    response_model=KnowledgeDocumentVersionSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_knowledge_document_version(
    company_id: UUID,
    document_id: UUID,
    payload: KnowledgeDocumentVersionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    document = db.scalar(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.id == document_id, KnowledgeDocument.company_id == company.id)
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    if document.status != "active":
        raise HTTPException(status_code=409, detail="Archived documents cannot receive new versions.")
    title = payload.title.strip() if payload.title is not None else document.title
    if not title:
        raise HTTPException(status_code=422, detail="A version title is required.")
    note = payload.change_note.strip() if payload.change_note else None
    return _store_knowledge_document_version(
        document=document,
        company_id=company.id,
        current_user=current_user,
        db=db,
        title=title,
        content=payload.content,
        language=payload.language,
        change_note=note,
        event_type="knowledge.document.version_created",
    )


@router.post(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/versions/{version_number}/restore",
    response_model=KnowledgeDocumentVersionSummary,
    status_code=status.HTTP_201_CREATED,
)
def restore_knowledge_document_version(
    company_id: UUID,
    document_id: UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    document = db.scalar(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.id == document_id, KnowledgeDocument.company_id == company.id)
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    if document.status != "active":
        raise HTTPException(status_code=409, detail="Restore the archived document before restoring a version.")
    source_version = db.scalar(
        select(KnowledgeDocumentVersion).where(
            KnowledgeDocumentVersion.document_id == document.id,
            KnowledgeDocumentVersion.company_id == company.id,
            KnowledgeDocumentVersion.version_number == version_number,
        )
    )
    if source_version is None:
        raise HTTPException(status_code=404, detail="Knowledge document version not found.")
    content = source_version.content_text
    language = source_version.language
    if content is None:
        old_chunks = db.scalars(
            select(KnowledgeChunk)
            .where(
                KnowledgeChunk.document_id == document.id,
                KnowledgeChunk.company_id == company.id,
                KnowledgeChunk.version_number == version_number,
            )
            .order_by(KnowledgeChunk.chunk_index)
        ).all()
        content = _reconstruct_knowledge_content(old_chunks)
        if old_chunks:
            language = old_chunks[0].language
    file_metadata = None
    file_bytes = None
    if source_version.source_type == "file_upload":
        source_file = db.scalar(
            select(KnowledgeDocumentFile).where(
                KnowledgeDocumentFile.document_id == document.id,
                KnowledgeDocumentFile.version_number == version_number,
                KnowledgeDocumentFile.company_id == company.id,
            )
        )
        if source_file is None:
            raise HTTPException(status_code=409, detail="Original file is unavailable for this version.")
        file_metadata = {
            "original_filename": source_version.original_filename,
            "media_type": source_version.media_type,
            "file_size_bytes": source_version.file_size_bytes,
            "file_sha256": source_version.file_sha256,
        }
        file_bytes = source_file.content
    return _store_knowledge_document_version(
        document=document,
        company_id=company.id,
        current_user=current_user,
        db=db,
        title=source_version.title,
        content=content,
        language=language,
        change_note=f"Restored from version {version_number}",
        event_type="knowledge.document.version_restored",
        source_version_number=version_number,
        source_type=source_version.source_type,
        file_metadata=file_metadata,
        file_bytes=file_bytes,
    )


async def _read_and_scan_upload(file: UploadFile) -> tuple[str, str, str, bytes, dict]:
    data = bytearray()
    while True:
        block = await file.read(64 * 1024)
        if not block:
            break
        if len(data) + len(block) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MB upload limit.")
        data.extend(block)
    raw = bytes(data)
    try:
        await asyncio.to_thread(scan_with_clamav, raw)
    except MalwareDetected:
        raise HTTPException(status_code=422, detail="Malware was detected; upload rejected.") from None
    except MalwareScannerUnavailable:
        raise HTTPException(status_code=503, detail="Malware scanner unavailable; upload blocked.") from None
    try:
        filename, media_type, extracted = await asyncio.to_thread(
            validate_and_extract, file.filename, file.content_type, raw
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    metadata = {
        "original_filename": filename,
        "media_type": media_type,
        "file_size_bytes": len(raw),
        "file_sha256": hashlib.sha256(raw).hexdigest(),
    }
    return filename, media_type, extracted, raw, metadata


@router.post(
    "/api/companies/{company_id}/knowledge/documents/upload",
    response_model=KnowledgeDocumentCreated,
    status_code=status.HTTP_201_CREATED,
)
async def upload_company_knowledge_document(
    company_id: UUID,
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=200),
    language: str = Form(default="und", min_length=2, max_length=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    filename, _media_type, extracted, raw, metadata = await _read_and_scan_upload(file)
    document_title = title.strip() if title is not None else filename
    if not document_title:
        raise HTTPException(status_code=422, detail="A document title is required.")
    chunks = split_text(extracted)
    if not chunks:
        raise HTTPException(status_code=422, detail="Uploaded file contains no usable text.")
    try:
        vectors = await asyncio.to_thread(_embed_texts_or_none, chunks)
    except KnowledgeProviderError:
        raise HTTPException(status_code=502, detail="Knowledge embedding failed; no document was stored.") from None

    document = KnowledgeDocument(
        id=uuid4(),
        company_id=company.id,
        created_by_user_id=current_user.id,
        title=document_title,
        source_type="file_upload",
        status="active",
        current_version_number=1,
    )
    version = KnowledgeDocumentVersion(
        id=uuid4(),
        company_id=company.id,
        document_id=document.id,
        version_number=1,
        title=document_title,
        source_type="file_upload",
        language=language,
        content_text=extracted,
        content_sha256=hashlib.sha256(extracted.encode("utf-8")).hexdigest(),
        created_by_user_id=current_user.id,
        change_note="Initial uploaded file",
        original_filename=metadata["original_filename"],
        media_type=metadata["media_type"],
        file_size_bytes=metadata["file_size_bytes"],
        file_sha256=metadata["file_sha256"],
    )
    try:
        db.add(document)
        db.flush()
        db.add(version)
        db.flush()
        db.add(
            KnowledgeDocumentFile(
                id=uuid4(), company_id=company.id, document_id=document.id,
                version_number=1, content=raw,
            )
        )
        db.flush()
        db.add_all(
            [
                KnowledgeChunk(
                    company_id=company.id, document_id=document.id, version_number=1,
                    chunk_index=index, content=chunk, language=language, embedding=vector,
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
                details={
                    "source_type": "file_upload",
                    "file_sha256": metadata["file_sha256"],
                    "file_size_bytes": metadata["file_size_bytes"],
                    "embedding_mode": "keyword_fallback" if any(vector is None for vector in vectors) else "semantic",
                },
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Uploaded document could not be stored.") from None
    return KnowledgeDocumentCreated(
        document_id=str(document.id),
        title=document.title,
        chunks_created=len(chunks),
        source_type="file_upload",
        status="active",
        current_version_number=1,
    )


@router.post(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/versions/upload",
    response_model=KnowledgeDocumentVersionSummary,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge_document_version(
    company_id: UUID,
    document_id: UUID,
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=200),
    language: str = Form(default="und", min_length=2, max_length=20),
    change_note: str | None = Form(default=None, max_length=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    filename, _media_type, extracted, raw, metadata = await _read_and_scan_upload(file)
    try:
        chunks = split_text(extracted)
    except ValueError:
        raise HTTPException(status_code=413, detail="Uploaded text is too large to process.") from None
    if not chunks:
        raise HTTPException(status_code=422, detail="Uploaded file contains no usable text.")
    try:
        vectors = await asyncio.to_thread(_embed_texts_or_none, chunks)
    except KnowledgeProviderError:
        raise HTTPException(status_code=502, detail="Knowledge embedding failed; no version was stored.") from None
    document = db.scalar(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.id == document_id, KnowledgeDocument.company_id == company.id)
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    if document.status != "active":
        raise HTTPException(status_code=409, detail="Archived documents cannot receive new versions.")
    version_title = title.strip() if title is not None else filename
    if not version_title:
        raise HTTPException(status_code=422, detail="A version title is required.")
    return _store_knowledge_document_version(
        document=document,
        company_id=company.id,
        current_user=current_user,
        db=db,
        title=version_title,
        content=extracted,
        language=language,
        change_note=change_note.strip() if change_note else None,
        event_type="knowledge.document.version_created",
        source_type="file_upload",
        file_metadata=metadata,
        file_bytes=raw,
        precomputed_vectors=vectors,
    )


@router.get(
    "/api/companies/{company_id}/knowledge/documents/{document_id}/versions/{version_number}/file",
)
def download_knowledge_document_file(
    company_id: UUID,
    document_id: UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="knowledge:manage"
    )
    version = db.scalar(
        select(KnowledgeDocumentVersion).where(
            KnowledgeDocumentVersion.document_id == document_id,
            KnowledgeDocumentVersion.company_id == company.id,
            KnowledgeDocumentVersion.version_number == version_number,
        )
    )
    if version is None or version.source_type != "file_upload":
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    stored = db.scalar(
        select(KnowledgeDocumentFile).where(
            KnowledgeDocumentFile.document_id == document_id,
            KnowledgeDocumentFile.company_id == company.id,
            KnowledgeDocumentFile.version_number == version_number,
        )
    )
    if stored is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    return Response(
        content=stored.content,
        media_type=version.media_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(version.original_filename or 'document')}",
            "Content-Length": str(version.file_size_bytes),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
