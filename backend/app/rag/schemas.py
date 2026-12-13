from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    title: str
    version: int
    filename: str
    content_type: str
    storage_key: str
    byte_size: int
    page_count: int
    chunk_count: int
    embedding_model_version: str
    status: str
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentListResponse(BaseModel):
    items: list[KnowledgeDocumentOut]
    total: int
    limit: int
    offset: int


class KnowledgeQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)


class CitationOut(BaseModel):
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    title: str
    version: int
    page: int
    chunk_index: int
    snippet: str
    score: float


class KnowledgeQueryResponse(BaseModel):
    query: str
    answer: str
    abstained: bool
    citations: list[CitationOut]
    retrieval_mode: str = "hybrid_rrf"
    embedding_model_version: str
