from __future__ import annotations

import json
import math
import uuid
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.agents.llm_adapter import get_agent_planner
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.llm_client import FreeTierQuotaTracker, call_openai_compatible_chat
from app.modules.hotels.models import Hotel
from app.rag.models import DocumentChunk, KnowledgeDocument
from app.rag.providers import get_rag_provider
from app.rag.service import ingest_knowledge_document, query_hotel_knowledge


def test_groq_config_and_llm_api_env_resolution(monkeypatch) -> None:
    monkeypatch.setenv("LLM_API", "gsk_test_dummy_key_value")
    monkeypatch.setenv("RAG_PROVIDER", "groq")
    monkeypatch.setenv("AGENT_PROVIDER", "groq")
    monkeypatch.delenv("RAG_API_BASE_URL", raising=False)
    monkeypatch.delenv("RAG_CHAT_MODEL", raising=False)
    get_settings.cache_clear()
    try:
        s = get_settings()
        assert s.effective_llm_api_key == "gsk_test_dummy_key_value"
        assert s.effective_llm_base_url == "https://api.groq.com/openai/v1"
        assert s.effective_llm_model == "openai/gpt-oss-120b"
        assert s.effective_embedding_provider == "fastembed"
        assert (
            s.model_copy(
                update={"rag_embedding_provider": "sentence_transformers"}
            ).effective_embedding_provider
            == "sentence_transformers"
        )
        assert s.effective_embedding_model == "sentence-transformers/all-MiniLM-L6-v2"
        assert s.rag_embedding_dim == 384

        alt = s.model_copy(update={"rag_chat_model": "openai/gpt-oss-20b"})
        assert alt.effective_llm_model == "openai/gpt-oss-20b"
    finally:
        get_settings.cache_clear()


def test_free_tier_429_retry_after_backoff_and_budget_enforcement() -> None:
    tracker = FreeTierQuotaTracker()
    settings = Settings(
        rag_provider="groq",
        agent_provider="groq",
        llm_api_key="gsk_test_dummy_key",
        llm_max_retries=2,
        llm_backoff_base_seconds=0.1,
        llm_min_request_interval_seconds=0.0,
        llm_max_completion_tokens=256,
        llm_session_request_budget=5,
        llm_session_token_budget=1000,
    )

    attempts = {"count": 0}

    def _fake_post(_url, headers=None, json=None, timeout=None):
        attempts["count"] += 1
        assert json["max_completion_tokens"] == 256
        assert json["reasoning_effort"] == "low"
        if attempts["count"] == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "0.01", "x-ratelimit-remaining-tokens": "0"},
                text="rate limit exceeded",
            )
        return httpx.Response(
            200,
            headers={"x-ratelimit-remaining-requests": "990", "x-ratelimit-remaining-tokens": "7800"},
            json={
                "model": "openai/gpt-oss-120b",
                "choices": [{"message": {"content": '{"status":"ok"}'}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )

    res = call_openai_compatible_chat(
        settings=settings,
        messages=[{"role": "user", "content": "hi"}],
        tracker=tracker,
        http_post=_fake_post,
    )
    assert res.parsed_json == {"status": "ok"}
    snap = tracker.snapshot()
    assert snap["rate_limit_429_count"] == 1
    assert snap["retries_used"] == 1
    assert snap["total_tokens"] == 70

    # Persistent daily quota exhaustion raises 429 cleanly (no paid or fake fallback)
    def _daily_429(_url, headers=None, json=None, timeout=None):
        return httpx.Response(429, text="Requests per day (RPD) limit reached")

    with pytest.raises(AppError) as exc_info:
        call_openai_compatible_chat(
            settings=settings,
            messages=[{"role": "user", "content": "hi"}],
            tracker=tracker,
            http_post=_daily_429,
        )
    assert exc_info.value.status_code == 429
    assert exc_info.value.code == "llm_quota_exhausted"
    assert tracker.snapshot()["quota_exhausted"] is True

    # Token budget limit triggers without making HTTP calls
    tok_tracker = FreeTierQuotaTracker()
    tok_tracker.state.total_tokens = 1000
    with pytest.raises(AppError) as tok_exc:
        call_openai_compatible_chat(
            settings=settings,
            messages=[{"role": "user", "content": "hi"}],
            tracker=tok_tracker,
            http_post=_fake_post,
        )
    assert tok_exc.value.status_code == 429
    assert tok_exc.value.code == "llm_token_budget_exceeded"


def test_no_silent_fake_fallback_when_live_llm_fails(monkeypatch) -> None:
    settings = Settings(
        rag_provider="groq",
        agent_provider="groq",
        llm_api_key="gsk_test_dummy_key",
        llm_max_retries=0,
        llm_min_request_interval_seconds=0.0,
    )
    monkeypatch.setattr(
        "app.core.llm_client._CHAT_HTTP_CLIENT.post",
        lambda *_a, **_kw: httpx.Response(503, text="upstream down"),
    )

    planner = get_agent_planner(settings)
    with pytest.raises(AppError) as p_err:
        planner.plan(
            actor_scope="guest",
            user_message="What time is breakfast?",
            confirm_action_id=None,
            pending_confirm_tool=None,
            menu_item_names=[],
        )
    assert p_err.value.status_code == 502

    rag_provider = get_rag_provider(settings)
    dummy_chunk = SimpleNamespace(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        title="Guide",
        version=1,
        page=1,
        chunk_index=0,
        text="Breakfast is 7:30 AM to 10:30 AM.",
        vec_score=0.9,
        kw_score=0.5,
        rrf_score=0.03,
    )
    with pytest.raises(AppError) as r_err:
        rag_provider.generate_answer(
            question="What time is breakfast?",
            chunks=[dummy_chunk],
        )
    assert r_err.value.status_code == 502


def test_real_minilm_embeddings_version_isolation(migrated_test_engine) -> None:
    pytest.importorskip("sentence_transformers")

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    fake_settings = Settings(rag_provider="fake", rag_embedding_provider="fake")
    real_emb_settings = Settings(
        rag_provider="fake",
        rag_embedding_provider="sentence_transformers",
        rag_embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        rag_embedding_dim=384,
    )

    real_provider = get_rag_provider(real_emb_settings)
    assert real_provider.model_version == "sentence-transformers/all-MiniLM-L6-v2-384"
    vecs = real_provider.embed(["Breakfast is served daily from 7:30 AM to 10:30 AM."])
    assert len(vecs) == 1
    assert len(vecs[0]) == 384
    norm = math.sqrt(sum(x * x for x in vecs[0]))
    assert abs(norm - 1.0) < 1e-3

    with SessionLocal() as session:
        hotel = Hotel(name="MiniLM Isolation Demo", slug=f"minilm-{uuid.uuid4().hex[:8]}")
        session.add(hotel)
        session.commit()

        actor_id = uuid.uuid4()
        # Ingest v1 with fake embeddings
        v1 = ingest_knowledge_document(
            session,
            hotel_id=hotel.id,
            actor_auth_user_id=actor_id,
            actor_role="owner",
            title="Breakfast Policy",
            filename="breakfast.txt",
            content_type="text/plain",
            raw_bytes=b"Breakfast is served from 7:30 AM to 10:30 AM in the courtyard.",
            settings=fake_settings,
        )
        assert v1.version == 1
        assert v1.embedding_model_version == "fake-hash-rag-v1-384"

        # Vector-only query under MiniLM must NOT match fake-hash chunks!
        isolated = query_hotel_knowledge(
            session,
            hotel_id=hotel.id,
            query="morning breakfast hours",
            settings=real_emb_settings,
            retrieval_mode="vector_only",
        )
        assert isolated.abstained is True
        assert isolated.citations == []

        # Re-ingest non-destructively with real MiniLM embeddings -> creates v2, supersedes v1
        v2 = ingest_knowledge_document(
            session,
            hotel_id=hotel.id,
            actor_auth_user_id=actor_id,
            actor_role="owner",
            title="Breakfast Policy",
            filename="breakfast.txt",
            content_type="text/plain",
            raw_bytes=b"Breakfast is served from 7:30 AM to 10:30 AM in the courtyard.",
            settings=real_emb_settings,
        )
        assert v2.version == 2
        assert v2.embedding_model_version == "sentence-transformers/all-MiniLM-L6-v2-384"
        assert session.get(KnowledgeDocument, v1.id).status == "superseded"

        # Vector-only query under MiniLM now finds v2 cleanly
        found = query_hotel_knowledge(
            session,
            hotel_id=hotel.id,
            query="What time is morning meal served?",
            settings=real_emb_settings,
            retrieval_mode="vector_only",
        )
        assert found.abstained is False
        assert found.citations[0].version == 2
        chunk_versions = set(
            session.scalars(
                select(DocumentChunk.embedding_model_version).where(
                    DocumentChunk.hotel_id == hotel.id
                )
            )
        )
        assert chunk_versions == {
            "fake-hash-rag-v1-384",
            "sentence-transformers/all-MiniLM-L6-v2-384",
        }
