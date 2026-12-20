from __future__ import annotations

import re
import uuid
from collections import defaultdict
from typing import Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.request_timing import time_phase
from app.modules.analytics.service import record_audit_log
from app.rag.chunker import chunk_pages
from app.rag.models import DocumentChunk, KnowledgeDocument
from app.rag.parser import parse_uploaded_document
from app.rag.providers import (
    RetrievedChunk,
    content_terms,
    get_rag_provider,
    strip_adversarial_sentences,
    tokenize_terms,
)
from app.rag.schemas import (
    CitationOut,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentOut,
    KnowledgeQueryResponse,
)

RRF_K = 60
_MIN_VECTOR_SIMILARITY = 0.08

_LIVE_PRICE_AVAILABILITY_RE = re.compile(
    r"("
    r"\b(live\s+(price|prices|rate|rates|availability|stock|inventory))\b|"
    r"\b(rooms?\s+available|available\s+rooms?|vacanc(y|ies)|rooms?\s+left)\b|"
    r"\b(how\s+much\s+(does|is|for|are)\s+.*\b(room|deluxe|suite|stay|tonight|today|price|rate))\b|"
    r"\b((current|today'?s|tonight'?s|seasonal)\s+(room\s+)?(price|rate|tariff))\b|"
    r"\b(is\s+.+\s+in\s+stock)\b"
    r")",
    re.IGNORECASE,
)


def is_live_price_or_availability_query(query: str) -> bool:
    return bool(_LIVE_PRICE_AVAILABILITY_RE.search(query))


def ingest_knowledge_document(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
    title: str | None,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    settings: Settings,
    commit: bool = True,
) -> KnowledgeDocumentOut:
    parsed = parse_uploaded_document(
        filename=filename,
        content_type=content_type,
        raw_bytes=raw_bytes,
        max_bytes=settings.rag_max_upload_bytes,
    )
    clean_title = (title or parsed.safe_filename).strip()[:200]
    if not clean_title:
        raise AppError(400, "invalid_title", "Document title cannot be blank")

    chunks_input = chunk_pages(
        parsed.pages,
        target_tokens=settings.rag_chunk_target_tokens,
        overlap_tokens=settings.rag_chunk_overlap_tokens,
    )
    if not chunks_input:
        raise AppError(400, "empty_document", "Document produced zero text chunks")

    provider = get_rag_provider(settings)
    vectors = provider.embed([c.text for c in chunks_input])
    if len(vectors) != len(chunks_input):
        raise AppError(
            502, "embedding_mismatch", "Embedding count did not match chunk count"
        )

    # Version cleanly per (hotel_id, title), superseding earlier active versions.
    existing_docs = session.scalars(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.hotel_id == hotel_id,
            KnowledgeDocument.title == clean_title,
        )
        .with_for_update()
    ).all()
    next_version = (
        max((d.version for d in existing_docs), default=0) + 1
    )
    for prior in existing_docs:
        if prior.status == "ready":
            prior.status = "superseded"

    doc_id = uuid.uuid4()
    storage_key = (
        f"hotel/{hotel_id}/{doc_id}/v{next_version}/{parsed.safe_filename}"
    )
    doc = KnowledgeDocument(
        id=doc_id,
        hotel_id=hotel_id,
        title=clean_title,
        version=next_version,
        filename=parsed.safe_filename,
        content_type=parsed.content_type,
        storage_key=storage_key,
        content_sha256=parsed.content_sha256,
        byte_size=parsed.byte_size,
        page_count=max(p.page for p in parsed.pages),
        embedding_model_version=provider.model_version,
        status="ready",
    )
    session.add(doc)
    session.flush()

    for ch_in, vec in zip(chunks_input, vectors, strict=True):
        session.add(
            DocumentChunk(
                hotel_id=hotel_id,
                document_id=doc.id,
                chunk_index=ch_in.chunk_index,
                page=ch_in.page,
                text=ch_in.text,
                token_count=ch_in.token_count,
                embedding_model_version=provider.model_version,
                embedding=vec,
            )
        )

    record_audit_log(
        session,
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action="knowledge.uploaded",
        entity_type="knowledge_document",
        entity_id=doc.id,
        metadata={
            "title": doc.title,
            "version": doc.version,
            "page_count": doc.page_count,
            "chunk_count": len(chunks_input),
            "embedding_model_version": provider.model_version,
        },
    )
    if commit:
        session.commit()
    session.refresh(doc)
    return KnowledgeDocumentOut(
        id=doc.id,
        hotel_id=doc.hotel_id,
        title=doc.title,
        version=doc.version,
        filename=doc.filename,
        content_type=doc.content_type,
        storage_key=doc.storage_key,
        byte_size=doc.byte_size,
        page_count=doc.page_count,
        chunk_count=len(chunks_input),
        embedding_model_version=doc.embedding_model_version,
        status=doc.status,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def list_knowledge_documents(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> KnowledgeDocumentListResponse:
    base_stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.hotel_id == hotel_id
    )
    if not include_inactive:
        base_stmt = base_stmt.where(KnowledgeDocument.status == "ready")

    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    docs = session.scalars(
        base_stmt.order_by(KnowledgeDocument.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    doc_ids = [d.id for d in docs]
    counts_by_doc: dict[uuid.UUID, int] = {}
    if doc_ids:
        count_rows = session.execute(
            select(DocumentChunk.document_id, func.count(DocumentChunk.id))
            .where(
                DocumentChunk.hotel_id == hotel_id,
                DocumentChunk.document_id.in_(doc_ids),
            )
            .group_by(DocumentChunk.document_id)
        ).all()
        counts_by_doc = {did: int(cnt) for did, cnt in count_rows}

    return KnowledgeDocumentListResponse(
        items=[
            KnowledgeDocumentOut(
                id=d.id,
                hotel_id=d.hotel_id,
                title=d.title,
                version=d.version,
                filename=d.filename,
                content_type=d.content_type,
                storage_key=d.storage_key,
                byte_size=d.byte_size,
                page_count=d.page_count,
                chunk_count=counts_by_doc.get(d.id, 0),
                embedding_model_version=d.embedding_model_version,
                status=d.status,
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in docs
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def delete_knowledge_document(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    document_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
) -> dict[str, object]:
    doc = session.scalar(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.hotel_id == hotel_id,
        )
        .with_for_update()
    )
    if doc is None or doc.status == "deleted":
        raise AppError(404, "not_found", "Knowledge document not found")

    session.execute(
        delete(DocumentChunk).where(
            DocumentChunk.hotel_id == hotel_id,
            DocumentChunk.document_id == doc.id,
        )
    )
    doc.status = "deleted"
    record_audit_log(
        session,
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action="knowledge.deleted",
        entity_type="knowledge_document",
        entity_id=doc.id,
        metadata={"title": doc.title, "version": doc.version},
    )
    session.commit()
    return {"deleted": True, "id": str(doc.id)}


def retrieve_knowledge_chunks(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    query: str,
    query_vector: list[float] | None,
    top_k: int,
    retrieval_mode: Literal["hybrid_rrf", "keyword_only", "vector_only"] = "hybrid_rrf",
    embedding_model_version: str | None = None,
) -> list[RetrievedChunk]:
    candidate_limit = max(top_k * 4, 20)

    # 1. pgvector cosine similarity search scoped strictly to hotel_id, ready docs, and matching embedding model
    vec_rows = []
    if retrieval_mode in ("hybrid_rrf", "vector_only") and query_vector is not None:
        distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
        vec_filters = [
            DocumentChunk.hotel_id == hotel_id,
            KnowledgeDocument.status == "ready",
        ]
        if embedding_model_version:
            vec_filters.append(
                DocumentChunk.embedding_model_version == embedding_model_version
            )
        vec_rows = session.execute(
            select(
                DocumentChunk,
                KnowledgeDocument.title,
                KnowledgeDocument.version,
                (1.0 - distance_expr).label("vec_score"),
            )
            .join(
                KnowledgeDocument,
                (KnowledgeDocument.id == DocumentChunk.document_id)
                & (KnowledgeDocument.hotel_id == DocumentChunk.hotel_id),
            )
            .where(*vec_filters)
            .order_by(distance_expr.asc())
            .limit(candidate_limit)
        ).all()

    # 2. PostgreSQL full-text keyword search (safe OR query over alphanumeric terms)
    kw_rows = []
    if retrieval_mode in ("hybrid_rrf", "keyword_only"):
        q_tokens = sorted(content_terms(query) or set(tokenize_terms(query)))
        if q_tokens:
            or_tsquery = func.to_tsquery("english", " | ".join(q_tokens))
            ts_vec = func.to_tsvector("english", DocumentChunk.text)
            kw_score_expr = func.ts_rank_cd(ts_vec, or_tsquery)
            kw_rows = session.execute(
                select(
                    DocumentChunk,
                    KnowledgeDocument.title,
                    KnowledgeDocument.version,
                    kw_score_expr.label("kw_score"),
                )
                .join(
                    KnowledgeDocument,
                    (KnowledgeDocument.id == DocumentChunk.document_id)
                    & (KnowledgeDocument.hotel_id == DocumentChunk.hotel_id),
                )
                .where(
                    DocumentChunk.hotel_id == hotel_id,
                    KnowledgeDocument.status == "ready",
                    ts_vec.op("@@")(or_tsquery),
                )
                .order_by(kw_score_expr.desc())
                .limit(candidate_limit)
            ).all()

    rrf_scores: dict[uuid.UUID, float] = defaultdict(float)
    vec_score_map: dict[uuid.UUID, float] = {}
    kw_score_map: dict[uuid.UUID, float] = {}
    chunk_meta: dict[uuid.UUID, tuple[DocumentChunk, str, int]] = {}

    for rank, (chunk, doc_title, doc_ver, vec_score) in enumerate(vec_rows, start=1):
        score_f = float(vec_score or 0.0)
        vec_score_map[chunk.id] = score_f
        chunk_meta[chunk.id] = (chunk, doc_title, doc_ver)
        if score_f >= _MIN_VECTOR_SIMILARITY:
            rrf_scores[chunk.id] += 1.0 / (RRF_K + rank)

    for rank, (chunk, doc_title, doc_ver, kw_score) in enumerate(kw_rows, start=1):
        score_f = float(kw_score or 0.0)
        kw_score_map[chunk.id] = score_f
        chunk_meta[chunk.id] = (chunk, doc_title, doc_ver)
        rrf_scores[chunk.id] += 1.0 / (RRF_K + rank)

    ranked_ids = sorted(
        rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True
    )[:top_k]

    results: list[RetrievedChunk] = []
    for cid in ranked_ids:
        chunk, doc_title, doc_ver = chunk_meta[cid]
        results.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                title=doc_title,
                version=doc_ver,
                page=chunk.page,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                vec_score=vec_score_map.get(cid, 0.0),
                kw_score=kw_score_map.get(cid, 0.0),
                rrf_score=rrf_scores[cid],
            )
        )
    return results


def query_hotel_knowledge(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    query: str,
    top_k: int = 5,
    settings: Settings,
    retrieval_mode: Literal["hybrid_rrf", "keyword_only", "vector_only"] = "hybrid_rrf",
) -> KnowledgeQueryResponse:
    clean_query = query.strip()
    if not clean_query:
        raise AppError(400, "invalid_query", "Knowledge query cannot be blank")

    provider = get_rag_provider(settings)

    if is_live_price_or_availability_query(clean_query):
        return KnowledgeQueryResponse(
            query=clean_query,
            answer=(
                "Hotel documents are static policy references only and are never used "
                "as authority for live room prices or live availability. Please check "
                "live availability or the room-service menu."
            ),
            abstained=True,
            citations=[],
            retrieval_mode=retrieval_mode,
            embedding_model_version=provider.model_version,
        )

    query_vec = None
    if retrieval_mode in ("hybrid_rrf", "vector_only"):
        with time_phase("embedding_ms"):
            query_vec = provider.embed([clean_query])[0]
    with time_phase("retrieval_ms"):
        retrieved = retrieve_knowledge_chunks(
            session,
            hotel_id=hotel_id,
            query=clean_query,
            query_vector=query_vec,
            top_k=top_k,
            retrieval_mode=retrieval_mode,
            embedding_model_version=provider.model_version,
        )
    answer_text, cited_ids, abstained = provider.generate_answer(
        question=clean_query, chunks=retrieved
    )

    if abstained:
        return KnowledgeQueryResponse(
            query=clean_query,
            answer=answer_text,
            abstained=True,
            citations=[],
            retrieval_mode=retrieval_mode,
            embedding_model_version=provider.model_version,
        )

    chunk_by_id = {c.chunk_id: c for c in retrieved}
    citations: list[CitationOut] = []
    for cid in cited_ids:
        ch = chunk_by_id.get(cid)
        if ch is None:
            continue
        snippet = strip_adversarial_sentences(ch.text)[:1200]
        citations.append(
            CitationOut(
                document_id=ch.document_id,
                chunk_id=ch.chunk_id,
                title=ch.title,
                version=ch.version,
                page=ch.page,
                chunk_index=ch.chunk_index,
                snippet=snippet,
                score=round(ch.rrf_score, 6),
            )
        )

    return KnowledgeQueryResponse(
        query=clean_query,
        answer=answer_text,
        abstained=False,
        citations=citations,
        retrieval_mode=retrieval_mode,
        embedding_model_version=provider.model_version,
    )
