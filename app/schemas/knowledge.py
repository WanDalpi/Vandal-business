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
    status: str = "active"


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

