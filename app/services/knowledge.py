"""Company-scoped knowledge ingestion and retrieval helpers."""
import math
import os
import re
from collections.abc import Sequence
from uuid import UUID

from openai import OpenAI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import KnowledgeChunk, KnowledgeDocument
from app.schemas.knowledge import KnowledgeSearchHit

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
MAX_CHUNKS = 100
CHUNK_SIZE = 1800
CHUNK_OVERLAP = 200
DEFAULT_MINIMUM_SIMILARITY = 0.35


class KnowledgeProviderNotConfigured(Exception):
    """Raised when the embedding provider is not configured."""


class KnowledgeProviderError(Exception):
    """Raised when embeddings cannot be generated safely."""


def split_text(text: str) -> list[str]:
    normalized = re.sub(r"\r\n?", "\n", text).strip()
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + CHUNK_SIZE, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind("\n", start + CHUNK_SIZE // 2, end)
            if boundary > start:
                end = boundary
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    if len(chunks) > MAX_CHUNKS:
        raise ValueError("Knowledge document exceeds the maximum chunk count.")
    return chunks


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise KnowledgeProviderNotConfigured
    if not texts:
        return []
    try:
        client = OpenAI(api_key=api_key)
        response = client.embeddings.create(
            model=os.getenv("OPENAI_EMBEDDING_MODEL", EMBEDDING_MODEL),
            input=list(texts),
            dimensions=EMBEDDING_DIMENSIONS,
        )
        vectors = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
    except Exception as exc:
        raise KnowledgeProviderError("Embedding provider could not process the knowledge content.") from exc
    if len(vectors) != len(texts) or any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
        raise KnowledgeProviderError("Embedding provider returned an unexpected vector shape.")
    return vectors


def _minimum_similarity() -> float:
    """Read the retrieval cutoff; invalid configuration must fail closed."""
    raw_value = os.getenv("KNOWLEDGE_MINIMUM_SIMILARITY")
    if raw_value is None or not raw_value.strip():
        return DEFAULT_MINIMUM_SIMILARITY
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise KnowledgeProviderError("Knowledge relevance threshold is invalid.") from exc
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise KnowledgeProviderError("Knowledge relevance threshold must be between 0 and 1.")
    return value


def retrieve_knowledge(
    db: Session,
    *,
    company_id: UUID,
    query: str,
    limit: int = 5,
) -> list[KnowledgeSearchHit]:
    """Retrieve sufficiently relevant passages only from the authorized company.

    The default relevance cutoff is a provisional, uncalibrated starting point, not a
    production calibration claim. Tune it against a representative evaluation
    set before enabling customer-facing use.
    """
    minimum_similarity = _minimum_similarity()
    active_chunk_count = db.scalar(
        select(func.count())
        .select_from(KnowledgeChunk)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.company_id == company_id,
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.status == "active",
            KnowledgeChunk.version_number == KnowledgeDocument.current_version_number,
        )
    )
    if not active_chunk_count:
        return []

    query_vector = embed_texts([query])[0]
    distance = KnowledgeChunk.embedding.cosine_distance(query_vector)
    rows = db.execute(
        select(KnowledgeChunk, KnowledgeDocument, distance.label("distance"))
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.company_id == company_id,
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.status == "active",
            KnowledgeChunk.version_number == KnowledgeDocument.current_version_number,
        )
        .order_by(distance)
        .limit(max(1, min(limit, 10)))
    ).all()

    hits: list[KnowledgeSearchHit] = []
    for chunk, document, distance_value in rows:
        similarity = 1.0 - float(distance_value)
        if not math.isfinite(similarity) or similarity < minimum_similarity:
            continue
        hits.append(
            KnowledgeSearchHit(
                document_id=str(document.id),
                title=document.title,
                excerpt=chunk.content,
                similarity=round(similarity, 4),
                chunk_index=chunk.chunk_index,
            )
        )
    return hits
