from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.stays.dependencies import get_current_guest
from app.modules.stays.schemas import GuestMeOut
from app.rag.schemas import (
    KnowledgeDocumentListResponse,
    KnowledgeDocumentOut,
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
)
from app.rag.service import (
    delete_knowledge_document,
    ingest_knowledge_document,
    list_knowledge_documents,
    query_hotel_knowledge,
)

router = APIRouter(tags=["knowledge"])


@router.post(
    "/hotels/{hotel_id}/knowledge/documents",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def post_upload_knowledge_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentOut:
    settings = get_settings()
    # Read at most max_upload_bytes + 1 to enforce size limit before processing.
    raw_bytes = await file.read(settings.rag_max_upload_bytes + 1)
    if len(raw_bytes) > settings.rag_max_upload_bytes:
        raise AppError(
            413,
            "file_too_large",
            f"Uploaded file exceeds maximum allowed size of {settings.rag_max_upload_bytes} bytes",
        )
    return ingest_knowledge_document(
        db,
        hotel_id=ctx.hotel_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
        title=title,
        filename=file.filename,
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        settings=settings,
    )


@router.get(
    "/hotels/{hotel_id}/knowledge/documents",
    response_model=KnowledgeDocumentListResponse,
)
def get_hotel_knowledge_documents(
    include_inactive: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentListResponse:
    return list_knowledge_documents(
        db,
        hotel_id=ctx.hotel_id,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )


@router.delete("/hotels/{hotel_id}/knowledge/documents/{document_id}")
def delete_hotel_knowledge_document(
    document_id: uuid.UUID,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return delete_knowledge_document(
        db,
        hotel_id=ctx.hotel_id,
        document_id=document_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
    )


@router.post(
    "/hotels/{hotel_id}/knowledge/query",
    response_model=KnowledgeQueryResponse,
)
def post_hotel_knowledge_query(
    payload: KnowledgeQueryRequest,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> KnowledgeQueryResponse:
    return query_hotel_knowledge(
        db,
        hotel_id=ctx.hotel_id,
        query=payload.query,
        top_k=payload.top_k,
        settings=get_settings(),
    )


@router.get("/guest/knowledge/query", response_model=KnowledgeQueryResponse)
def get_guest_knowledge_query(
    q: str = Query(min_length=1, max_length=500),
    top_k: int = Query(default=5, ge=1, le=20),
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> KnowledgeQueryResponse:
    return query_hotel_knowledge(
        db,
        hotel_id=guest.hotel_id,
        query=q,
        top_k=top_k,
        settings=get_settings(),
    )


@router.post("/guest/knowledge/query", response_model=KnowledgeQueryResponse)
def post_guest_knowledge_query(
    payload: KnowledgeQueryRequest,
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> KnowledgeQueryResponse:
    return query_hotel_knowledge(
        db,
        hotel_id=guest.hotel_id,
        query=payload.query,
        top_k=payload.top_k,
        settings=get_settings(),
    )
