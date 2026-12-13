from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

EMBEDDING_DIMENSIONS = 384
DOCUMENT_STATUSES = ("ready", "superseded", "deleted")


class KnowledgeDocument(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_knowledge_documents_id_hotel"),
        UniqueConstraint(
            "hotel_id",
            "title",
            "version",
            name="uq_knowledge_documents_hotel_title_ver",
        ),
        CheckConstraint(
            "status IN ('ready', 'superseded', 'deleted')",
            name="status_valid",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("page_count >= 1", name="page_count_positive"),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(80), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    embedding_model_version: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ready", server_default="ready"
    )

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        overlaps="chunks",
    )


class DocumentChunk(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_doc_idx"
        ),
        ForeignKeyConstraint(
            ["document_id", "hotel_id"],
            ["knowledge_documents.id", "knowledge_documents.hotel_id"],
            ondelete="CASCADE",
            name="fk_document_chunks_doc_hotel",
        ),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint("page >= 1", name="page_positive"),
        CheckConstraint("token_count >= 1", name="token_count_positive"),
        Index(
            "ix_document_chunks_text_fts",
            text("to_tsvector('english', text)"),
            postgresql_using="gin",
        ),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_model_version: Mapped[str] = mapped_column(String(120), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(EMBEDDING_DIMENSIONS), nullable=False
    )

    document: Mapped["KnowledgeDocument"] = relationship(
        back_populates="chunks",
        overlaps="chunks",
    )
