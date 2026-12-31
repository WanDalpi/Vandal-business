from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeDocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=100000)
    language: str = Field(default="und", min_length=2, max_length=20)


class KnowledgeDocumentCreated(BaseModel):
    document_id: str
    title: str
    chunks_created: int
    source_type: str = "manual_text"
    status: str = "active"
    current_version_number: int = 1


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=2000)
    limit: int = Field(default=5, ge=1, le=10)


class KnowledgeSearchHit(BaseModel):
    document_id: str
    title: str
    excerpt: str
    similarity: float
    chunk_index: int
    retrieval_method: Literal["semantic", "keyword"] = "semantic"



class KnowledgeDocumentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)


class KnowledgeDocumentSummary(BaseModel):
    document_id: str
    title: str
    source_type: str
    status: str
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
    archived_by_user_id: str | None = None
    chunk_count: int
    current_version_number: int


class KnowledgeDocumentVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=100000)
    language: str = Field(default="und", min_length=2, max_length=20)
    change_note: str | None = Field(default=None, max_length=500)


class KnowledgeDocumentVersionSummary(BaseModel):
    document_id: str
    version_number: int
    title: str
    source_type: str
    language: str
    content_sha256: str | None = None
    created_by_user_id: str
    created_at: datetime
    change_note: str | None = None
    is_current: bool
    original_filename: str | None = None
    media_type: str | None = None
    file_size_bytes: int | None = None
    file_sha256: str | None = None
