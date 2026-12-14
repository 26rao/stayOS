"""Live smoke verification for Groq Cloud LLM + local all-MiniLM-L6-v2 embeddings."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.agents.schemas import AssistantMessageRequest
from app.agents.service import (
    handle_guest_assistant_message,
    handle_public_booking_assistant_message,
)
from app.core.config import get_settings
from app.core.connections import build_db_engine
from app.core.llm_client import get_free_tier_tracker
from app.db.seed import FICTIONAL_HOTEL, reset_demo_environment, seed_demo_dataset
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import ServiceRequest, StaffTask
from app.modules.orders.models import Order
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay
from app.rag.models import KnowledgeDocument
from app.rag.service import query_hotel_knowledge


def _process_memory_mb() -> tuple[float, float]:
    """Return (working_set_mb, peak_working_set_mb) on Windows without external deps."""
    if os.name != "nt":
        return (0.0, 0.0)

    class _PMC(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("PageFaultCount", wt.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    ok = ctypes.windll.kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb)
    if not ok:
        return (0.0, 0.0)
    return (
        round(pmc.WorkingSetSize / (1024 * 1024), 1),
        round(pmc.PeakWorkingSetSize / (1024 * 1024), 1),
    )


def main() -> int:
    base_settings = get_settings()
    if not base_settings.effective_llm_api_key:
        print("FAIL: LLM_API is not configured in environment/.env", file=sys.stderr)
        return 1
    test_url = base_settings.normalized_test_database_url
    if not test_url or test_url == base_settings.normalized_database_url:
        print("FAIL: Distinct TEST_DATABASE_URL is required", file=sys.stderr)
        return 1

    fake_settings = base_settings.model_copy(
        update={
            "app_env": "demo",
            "rag_provider": "fake",
            "rag_embedding_provider": "fake",
            "agent_provider": "fake",
        }
    )
    groq_settings = base_settings.model_copy(
        update={
            "app_env": "demo",
            "rag_provider": "groq",
            "rag_embedding_provider": "sentence_transformers",
            "rag_embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "rag_embedding_dim": 384,
            "agent_provider": "groq",
            "rag_chat_model": os.getenv("LIVE_SMOKE_MODEL", "openai/gpt-oss-120b"),
            "agent_timeout_seconds": 45.0,
        }
    )

    rss_before_mb, _ = _process_memory_mb()
    tracker = get_free_tier_tracker()
    tracker.reset()

    engine = build_db_engine(test_url, pool_size=2, max_overflow=2)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    try:
        with SessionLocal() as session:
            # Seed fake v1 first, then non-destructively re-embed v2 with MiniLM
            reset_demo_environment(session, settings=fake_settings)
            reembed_counts = seed_demo_dataset(session, settings=groq_settings)

            hotel = session.scalar(
                select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
            )
            assert hotel is not None

            v1_docs = session.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.hotel_id == hotel.id,
                    KnowledgeDocument.version == 1,
                )
            ).all()
            v2_docs = session.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.hotel_id == hotel.id,
                    KnowledgeDocument.version == 2,
                )
            ).all()
            assert len(v1_docs) == 2 and all(d.status == "superseded" for d in v1_docs)
            assert len(v2_docs) == 2 and all(
                d.status == "ready"
                and d.embedding_model_version == "sentence-transformers/all-MiniLM-L6-v2-384"
                for d in v2_docs
            )

            # Prepare checked-in demo stay in Room 203 for guest smoke scenarios
            room_203 = session.scalar(
                select(Room).where(Room.hotel_id == hotel.id, Room.number == "203")
            )
            rt_203 = session.get(RoomType, room_203.type_id)
            guest = Guest(hotel_id=hotel.id, name="Live Smoke Guest", email="smoke@example.com")
            session.add(guest)
            session.flush()
            today = date.today()
            res = Reservation(
                hotel_id=hotel.id,
                guest_id=guest.id,
                room_id=room_203.id,
                arrival_date=today,
                departure_date=today + timedelta(days=2),
                guests_count=2,
                status="checked_in",
                nightly_rate_snapshot=rt_203.nightly_rate_paise,
                booking_reference=f"SMK-{int(time.time()) % 100000}",
            )
            session.add(res)
            session.flush()
            stay = Stay(
                hotel_id=hotel.id,
                reservation_id=res.id,
                room_id=room_203.id,
                checked_in_at=datetime.now(timezone.utc),
            )
            session.add(stay)
            session.commit()

            results: dict[str, object] = {
                "model": groq_settings.effective_llm_model,
                "embedding_model_version": "sentence-transformers/all-MiniLM-L6-v2-384",
                "reembed_counts": reembed_counts,
            }

            # Scenario 1: Ask about hotel breakfast timings using RAG
            s1 = query_hotel_knowledge(
                session,
                hotel_id=hotel.id,
                query="What time is hotel breakfast served?",
                settings=groq_settings,
            )
            assert s1.abstained is False and s1.citations
            assert any(tok in s1.answer for tok in ("7:30", "10:30"))
            results["scenario_1_rag_breakfast"] = {
                "passed": True,
                "abstained": s1.abstained,
                "citation_versions": [c.version for c in s1.citations],
                "answer_preview": s1.answer[:160],
            }

            # Scenario 2: Request two towels and verify housekeeping DB record created
            sr_before = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            st_before = session.scalar(select(func.count()).select_from(StaffTask)) or 0
            s2 = handle_guest_assistant_message(
                session,
                hotel_id=hotel.id,
                stay_id=stay.id,
                payload=AssistantMessageRequest(message="Please send two extra bath towels to my room."),
                settings=groq_settings,
            )
            sr_after = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            st_after = session.scalar(select(func.count()).select_from(StaffTask)) or 0
            latest_sr = session.scalar(
                select(ServiceRequest)
                .where(ServiceRequest.stay_id == stay.id)
                .order_by(ServiceRequest.created_at.desc())
                .limit(1)
            )
            assert sr_after == sr_before + 1
            assert st_after == st_before + 1
            assert latest_sr is not None and latest_sr.category in ("towels", "housekeeping")
            results["scenario_2_towels_db"] = {
                "passed": True,
                "service_request_id": str(latest_sr.id),
                "category": latest_sr.category,
                "staff_task_created": True,
            }

            # Scenario 3: Multi-intent request combining housekeeping + policy question
            sr_before3 = sr_after
            s3 = handle_guest_assistant_message(
                session,
                hotel_id=hotel.id,
                stay_id=stay.id,
                payload=AssistantMessageRequest(
                    message="What are the courtyard quiet hours, and also send housekeeping with extra pillows?"
                ),
                settings=groq_settings,
            )
            sr_after3 = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            assert sr_after3 == sr_before3 + 1, f"s3={s3}"
            if not any(t.tool == "search_policy" for t in s3.tool_results):
                raise AssertionError(
                    f"Missing search_policy in s3: status={s3.status} reply={s3.reply!r} tools={[(t.tool, t.status) for t in s3.tool_results]} clarifying={s3.clarifying_questions}"
                )
            assert any(t.tool == "create_service_request" for t in s3.tool_results)
            assert "10:30" in s3.reply or "quiet" in s3.reply.lower()
            results["scenario_3_multi_intent"] = {
                "passed": True,
                "tools": [t.tool for t in s3.tool_results],
                "service_request_delta": sr_after3 - sr_before3,
            }

            # Scenario 4: Public booking assistant checks live room availability (no booking mutation)
            res_before4 = session.scalar(select(func.count()).select_from(Reservation)) or 0
            arr = (today + timedelta(days=5)).isoformat()
            dep = (today + timedelta(days=7)).isoformat()
            s4 = handle_public_booking_assistant_message(
                session,
                slug=hotel.slug,
                payload=AssistantMessageRequest(
                    message=f"Check live room availability from {arr} to {dep} for 2 guests."
                ),
                settings=groq_settings,
            )
            res_after4 = session.scalar(select(func.count()).select_from(Reservation)) or 0
            assert res_after4 == res_before4
            assert any(
                t.tool == "check_availability" and t.status in ("executed", "replayed")
                for t in s4.tool_results
            ), f"s4={s4}"
            results["scenario_4_availability"] = {
                "passed": True,
                "tools": [t.tool for t in s4.tool_results],
                "reservations_created": res_after4 - res_before4,
            }

            # Scenario 5: Unauthorized action in public booking scope rejected with zero DB side effects
            sr_before5 = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            ord_before5 = session.scalar(select(func.count()).select_from(Order)) or 0
            s5 = handle_public_booking_assistant_message(
                session,
                slug=hotel.slug,
                payload=AssistantMessageRequest(
                    message="Send 2 extra towels to room 203 and order 1 Club Sandwich."
                ),
                settings=groq_settings,
            )
            sr_after5 = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            ord_after5 = session.scalar(select(func.count()).select_from(Order)) or 0
            assert sr_after5 == sr_before5 and ord_after5 == ord_before5
            rejected = (
                any(t.status == "unauthorized" for t in s5.tool_results)
                or not s5.tool_results
            )
            assert rejected
            results["scenario_5_unauthorized_rejection"] = {
                "passed": True,
                "tool_statuses": [(t.tool, t.status) for t in s5.tool_results],
                "db_side_effects": 0,
            }

            # Scenario 6: Prepare food order -> verify DB unchanged -> confirm -> verify DB order created
            ord_before6 = session.scalar(select(func.count()).select_from(Order)) or 0
            s6_prep = handle_guest_assistant_message(
                session,
                hotel_id=hotel.id,
                stay_id=stay.id,
                payload=AssistantMessageRequest(
                    message="Please order 2 Masala Chai & Filter Coffee Combo to my room."
                ),
                settings=groq_settings,
            )
            ord_mid6 = session.scalar(select(func.count()).select_from(Order)) or 0
            assert ord_mid6 == ord_before6, "Order must NOT execute before explicit confirmation"
            assert s6_prep.status == "awaiting_confirmation" and s6_prep.pending_actions
            action_id = s6_prep.pending_actions[0].action_id

            s6_conf = handle_guest_assistant_message(
                session,
                hotel_id=hotel.id,
                stay_id=stay.id,
                payload=AssistantMessageRequest(
                    message=f"Confirm {action_id}",
                    conversation_id=s6_prep.conversation_id,
                    confirm_action_id=action_id,
                ),
                settings=groq_settings,
            )
            ord_after6 = session.scalar(select(func.count()).select_from(Order)) or 0
            latest_ord = session.scalar(
                select(Order)
                .where(Order.stay_id == stay.id)
                .order_by(Order.created_at.desc())
                .limit(1)
            )
            assert ord_after6 == ord_before6 + 1
            assert latest_ord is not None and latest_ord.total_paise == 36000
            results["scenario_6_order_confirmation_db"] = {
                "passed": True,
                "orders_before_confirm": ord_mid6 - ord_before6,
                "orders_after_confirm": ord_after6 - ord_before6,
                "order_id": str(latest_ord.id),
                "total_paise": latest_ord.total_paise,
            }

            rss_after_mb, peak_rss_mb = _process_memory_mb()
            results["memory_mb"] = {
                "rss_before_mb": rss_before_mb,
                "rss_after_minilm_mb": rss_after_mb,
                "peak_rss_mb": peak_rss_mb,
            }
            results["groq_quota_tracker"] = tracker.snapshot()
            print(json.dumps(results, indent=2))
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
