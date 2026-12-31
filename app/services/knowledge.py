"""Company-scoped knowledge ingestion and retrieval helpers."""
import math
import os
import re
import unicodedata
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


def keyword_only_enabled() -> bool:
    """Return whether keyword-only mode is explicitly selected."""
    mode = os.getenv("KNOWLEDGE_EMBEDDINGS_MODE", "auto").strip().lower()
    if mode == "keyword":
        return True
    if mode == "auto":
        return False
    raise KnowledgeProviderError(
        "KNOWLEDGE_EMBEDDINGS_MODE must be either 'auto' or 'keyword'."
    )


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


_KEYWORD_STOP_WORDS = frozenset({
    # English
    "the", "and", "for", "with", "that", "this", "what", "when", "where", "how",
    "your", "you", "are", "our", "from", "have", "will", "please", "can", "could",
    # German
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einem",
    "und", "oder", "für", "mit", "ist", "sind", "wie", "was", "wann", "wo",
    "bitte", "ich", "wir", "sie", "mein", "meine", "möchte", "kann", "können",
    # Polish
    "czy", "jak", "gdzie", "kiedy", "jest", "są", "dla", "oraz", "proszę",
    "można", "moje", "moja", "chcę", "mam", "ten", "ta", "to", "nie",
    # Turkish
    "bir", "ve", "ile", "için", "nedir", "nasıl", "hangi", "lütfen", "ben",
    # Ukrainian
    "що", "коли", "де", "це", "або", "будь", "ласка",
    # Arabic
    "من", "في", "على", "إلى", "عن", "هذا", "هذه", "ما", "كيف", "متى",
})
MAX_KEYWORD_CANDIDATES = 500
DEFAULT_KEYWORD_MINIMUM_SCORE = 0.35


def _keyword_terms(value: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = "".join(
        character for character in normalized if unicodedata.category(character) != "Mn"
    )
    return {
        token
        for token in re.findall(r"[^\W_]{2,}", normalized)
        if len(token) >= 3 and token not in _KEYWORD_STOP_WORDS
    }


def _retrieve_keyword_knowledge(
    db: Session,
    *,
    company_id: UUID,
    query: str,
    limit: int,
    only_missing_embeddings: bool = False,
) -> list[KnowledgeSearchHit]:
    """Bounded lexical retrieval; it never sends text to an external provider."""
    query_terms = _keyword_terms(query)
    if not query_terms:
        return []

    statement = (
        select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.company_id == company_id,
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.status == "active",
            KnowledgeChunk.version_number == KnowledgeDocument.current_version_number,
        )
        .order_by(KnowledgeDocument.updated_at.desc(), KnowledgeChunk.chunk_index.asc())
        .limit(MAX_KEYWORD_CANDIDATES)
    )
    if only_missing_embeddings:
        statement = statement.where(KnowledgeChunk.embedding.is_(None))

    rows = db.execute(statement).all()
    ranked: list[tuple[float, KnowledgeSearchHit]] = []
    for chunk, document in rows:
        passage_terms = _keyword_terms(f"{document.title}\n{chunk.content}")
        score = len(query_terms.intersection(passage_terms)) / len(query_terms)
        if score < DEFAULT_KEYWORD_MINIMUM_SCORE:
            continue
        ranked.append(
            (
                score,
                KnowledgeSearchHit(
                    document_id=str(document.id),
                    title=document.title,
                    excerpt=chunk.content,
                    similarity=round(score, 4),
                    chunk_index=chunk.chunk_index,
                    retrieval_method="keyword",
                ),
            )
        )
    ranked.sort(key=lambda item: (-item[0], item[1].title.casefold(), item[1].chunk_index))
    return [hit for _score, hit in ranked[: max(1, min(limit, 10))]]


def retrieve_knowledge(
    db: Session,
    *,
    company_id: UUID,
    query: str,
    limit: int = 5,
) -> list[KnowledgeSearchHit]:
    """Retrieve sufficiently relevant passages only from the authorized company.

    Without OPENAI_API_KEY, use bounded local keyword matching. When embeddings
    are available, keep semantic ranking for embedded chunks and append lexical
    matches from chunks that were stored without embeddings.
    """
    embedding_provider_configured = (
        not keyword_only_enabled() and bool(os.getenv("OPENAI_API_KEY", "").strip())
    )
    minimum_similarity = _minimum_similarity() if embedding_provider_configured else None
    active_filters = (
        KnowledgeChunk.company_id == company_id,
        KnowledgeDocument.company_id == company_id,
        KnowledgeDocument.status == "active",
        KnowledgeChunk.version_number == KnowledgeDocument.current_version_number,
    )
    active_chunk_count = db.scalar(
        select(func.count())
        .select_from(KnowledgeChunk)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(*active_filters)
    )
    if not active_chunk_count:
        return []

    if not embedding_provider_configured:
        return _retrieve_keyword_knowledge(
            db, company_id=company_id, query=query, limit=limit
        )

    embedded_chunk_count = db.scalar(
        select(func.count())
        .select_from(KnowledgeChunk)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(*active_filters, KnowledgeChunk.embedding.is_not(None))
    )
    if not embedded_chunk_count:
        return _retrieve_keyword_knowledge(
            db, company_id=company_id, query=query, limit=limit
        )

    query_vector = embed_texts([query])[0]
    distance = KnowledgeChunk.embedding.cosine_distance(query_vector)
    rows = db.execute(
        select(KnowledgeChunk, KnowledgeDocument, distance.label("distance"))
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(*active_filters, KnowledgeChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(max(1, min(limit, 10)))
    ).all()

    if minimum_similarity is None:
        raise KnowledgeProviderError("Semantic relevance threshold is unavailable.")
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
                retrieval_method="semantic",
            )
        )

    keyword_hits = _retrieve_keyword_knowledge(
        db,
        company_id=company_id,
        query=query,
        limit=limit,
        only_missing_embeddings=True,
    )
    return (hits + keyword_hits)[: max(1, min(limit, 10))]
