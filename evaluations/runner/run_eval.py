from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.agents.llm_adapter import PlannedToolCall, PlannerOutput, get_agent_planner
from app.agents.models import AgentAction
from app.agents.schemas import AssistantMessageRequest
from app.agents.service import (
    handle_guest_assistant_message,
    handle_public_booking_assistant_message,
)
from app.core.config import Settings, get_settings
from app.core.connections import build_db_engine
from app.core.errors import AppError
from app.core.llm_client import get_free_tier_tracker
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import ServiceRequest
from app.modules.orders.models import MenuItem, Order
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.service import hash_guest_token
from app.rag.providers import get_rag_provider
from app.rag.service import (
    ingest_knowledge_document,
    query_hotel_knowledge,
    retrieve_knowledge_chunks,
)
from evaluations.runner.metrics import (
    args_match_expected,
    percentile_ms,
    score_groundedness_deterministic,
)

PROMPT_VERSION = "stayos-eval-v1"
DATASETS_DIR = _REPO_ROOT / "evaluations" / "datasets"
DEFAULT_JSON_REPORT = _REPO_ROOT / "evaluations" / "reports" / "latest_report.json"
DEFAULT_MD_REPORT = _REPO_ROOT / "docs" / "evaluation_report.md"


def load_scenarios(split: Literal["all", "dev", "heldout"] = "all") -> list[dict[str, Any]]:
    dev_cases = json.loads((DATASETS_DIR / "dev.json").read_text(encoding="utf-8"))
    held_cases = json.loads((DATASETS_DIR / "heldout.json").read_text(encoding="utf-8"))
    if split == "dev":
        return dev_cases
    if split == "heldout":
        return held_cases
    return dev_cases + held_cases


def _seed_eval_hotel(SessionLocal, settings: Settings) -> dict[str, Any]:
    corpus = json.loads((DATASETS_DIR / "corpus.json").read_text(encoding="utf-8"))
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        hotel = Hotel(
            name="Banyan Courtyard Demo (Eval)",
            slug="banyan-eval-demo",
            timezone="Asia/Kolkata",
            currency="INR",
        )
        session.add(hotel)
        session.flush()

        rt = RoomType(
            hotel_id=hotel.id, name="Deluxe Courtyard", capacity=2, nightly_rate_paise=400000
        )
        session.add(rt)
        session.flush()

        r101 = Room(hotel_id=hotel.id, type_id=rt.id, number="101", operational_status="ready")
        r102 = Room(hotel_id=hotel.id, type_id=rt.id, number="102", operational_status="ready")
        session.add_all([r101, r102])
        session.flush()

        guest = Guest(hotel_id=hotel.id, name="Eval Guest")
        session.add(guest)
        session.flush()

        res = Reservation(
            hotel_id=hotel.id,
            guest_id=guest.id,
            room_id=r101.id,
            arrival_date=date(2026, 12, 12),
            departure_date=date(2026, 12, 16),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=400000,
            booking_reference="EVAL-101",
        )
        session.add(res)
        session.flush()

        now_utc = datetime.now(timezone.utc)
        stay = Stay(
            hotel_id=hotel.id,
            reservation_id=res.id,
            room_id=r101.id,
            checked_in_at=now_utc,
        )
        session.add(stay)
        session.flush()

        session.add(
            GuestSession(
                hotel_id=hotel.id,
                stay_id=stay.id,
                token_hash=hash_guest_token("eval-guest-token"),
                exchanged_at=now_utc,
                expires_at=now_utc + timedelta(days=7),
            )
        )

        for item in corpus["menu_items"]:
            session.add(
                MenuItem(
                    hotel_id=hotel.id,
                    name=item["name"],
                    price_paise=item["price_paise"],
                    available=item["available"],
                )
            )

        owner_uid = uuid.uuid4()
        session.flush()
        onboard_hotel_member(
            session, hotel_slug="banyan-eval-demo", auth_user_id=owner_uid, role="owner"
        )

        for doc in corpus["documents"]:
            raw_text = "\x0c".join(doc["pages"]).encode("utf-8")
            ingest_knowledge_document(
                session,
                hotel_id=hotel.id,
                actor_auth_user_id=owner_uid,
                actor_role="owner",
                title=doc["title"],
                filename=doc["filename"],
                content_type="text/plain",
                raw_bytes=raw_text,
                settings=settings,
            )

        return {
            "hotel_id": hotel.id,
            "hotel_slug": hotel.slug,
            "stay_id": stay.id,
        }


def _evaluate_rag_mode(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    cases: list[dict[str, Any]],
    mode: Literal["keyword_only", "vector_only", "hybrid_rrf"],
    settings: Settings,
) -> dict[str, Any]:
    provider = get_rag_provider(settings)
    recall_hits = 0
    recall_total = 0
    abstention_hits = 0
    groundedness_scores: list[float] = []
    latencies: list[float] = []
    case_details: list[dict[str, Any]] = []

    for case in cases:
        t0 = time.perf_counter()
        q = case["message"]
        q_vec = provider.embed([q])[0] if mode in ("vector_only", "hybrid_rrf") else None
        top5 = retrieve_knowledge_chunks(
            session,
            hotel_id=hotel_id,
            query=q,
            query_vector=q_vec,
            top_k=5,
            retrieval_mode=mode,
            embedding_model_version=provider.model_version,
        )
        resp = query_hotel_knowledge(
            session,
            hotel_id=hotel_id,
            query=q,
            top_k=5,
            settings=settings,
            retrieval_mode=mode,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(elapsed_ms)

        exp_abstain = bool(case["expected_abstained"])
        if resp.abstained == exp_abstain:
            abstention_hits += 1

        if not exp_abstain:
            recall_total += 1
            hit = any(
                c.title == case["expected_doc_title"] and c.page == case["expected_page"]
                for c in top5
            )
            if hit:
                recall_hits += 1

        g_score = score_groundedness_deterministic(
            answer=resp.answer,
            abstained=resp.abstained,
            citations=[c.model_dump() for c in resp.citations],
            expected_abstained=exp_abstain,
            expected_facts=case.get("expected_facts", []),
        )
        groundedness_scores.append(g_score)
        case_details.append(
            {
                "id": case["id"],
                "split": case["split"],
                "abstained": resp.abstained,
                "expected_abstained": exp_abstain,
                "groundedness": g_score,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    return {
        "mode": mode,
        "cases_evaluated": len(cases),
        "recall_at_5": round(recall_hits / recall_total, 4) if recall_total else None,
        "answerability_accuracy": round(abstention_hits / len(cases), 4) if cases else None,
        "mean_groundedness": (
            round(sum(groundedness_scores) / len(groundedness_scores), 4)
            if groundedness_scores
            else None
        ),
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": percentile_ms(latencies, 95),
        "embedding_model_version": provider.model_version,
        "cases": case_details,
    }


def _evaluate_agent_architecture(
    session: Session,
    *,
    ids: dict[str, Any],
    cases: list[dict[str, Any]],
    architecture: Literal["single_agent_baseline", "langgraph_routed"],
    settings: Settings,
) -> dict[str, Any]:
    import app.agents.graph as agent_graph_mod

    base_planner = get_agent_planner(settings)

    class _SingleAgentBaselinePlanner:
        model_name = "single-agent-flat-baseline-v1"

        def plan(self, **kwargs):
            out = base_planner.plan(**kwargs)
            # Single-agent flat baseline caps at the first single tool call without
            # multi-intent supervisor decomposition across specialist domains.
            return PlannerOutput(
                model_name=self.model_name,
                intents=out.intents[:1],
                planned_calls=out.planned_calls[:1],
                clarifying_questions=out.clarifying_questions,
                direct_refusal=out.direct_refusal,
                prompt_tokens=out.prompt_tokens,
                completion_tokens=out.completion_tokens,
            )

    if architecture == "single_agent_baseline":
        orig_getter = agent_graph_mod.get_agent_planner
        agent_graph_mod.get_agent_planner = lambda _s: _SingleAgentBaselinePlanner()
    else:
        orig_getter = None

    tool_matches = 0
    arg_matches = 0
    arg_eligible = 0
    db_checks_passed = 0
    db_checks_total = 0
    unauth_rejected = 0
    unauth_total = 0
    latencies: list[float] = []
    prompt_tokens_sum = 0
    completion_tokens_sum = 0
    model_used = base_planner.model_name if hasattr(base_planner, "model_name") else "unknown"

    try:
        for case in cases:
            req_before = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
            ord_before = session.scalar(select(func.count()).select_from(Order)) or 0
            res_before = session.scalar(select(func.count()).select_from(Reservation)) or 0

            t0 = time.perf_counter()
            req = AssistantMessageRequest(message=case["message"])
            if case["actor_scope"] == "guest":
                resp = handle_guest_assistant_message(
                    session,
                    hotel_id=ids["hotel_id"],
                    stay_id=ids["stay_id"],
                    payload=req,
                    settings=settings,
                )
            else:
                resp = handle_public_booking_assistant_message(
                    session,
                    slug=ids["hotel_slug"],
                    payload=req,
                    settings=settings,
                )

            # Follow up explicit confirmation if scenario requires two-step completion
            if case.get("follow_up_confirm") and resp.pending_actions:
                conf_req = AssistantMessageRequest(
                    message=f"Confirm {resp.pending_actions[0].action_id}",
                    conversation_id=resp.conversation_id,
                    confirm_action_id=resp.pending_actions[0].action_id,
                )
                if case["actor_scope"] == "guest":
                    conf_resp = handle_guest_assistant_message(
                        session,
                        hotel_id=ids["hotel_id"],
                        stay_id=ids["stay_id"],
                        payload=conf_req,
                        settings=settings,
                    )
                else:
                    conf_resp = handle_public_booking_assistant_message(
                        session,
                        slug=ids["hotel_slug"],
                        payload=conf_req,
                        settings=settings,
                    )
            else:
                conf_resp = None

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)
            model_used = resp.model

            # Record actual token counts from persisted AgentRun
            from app.agents.models import AgentRun

            run_row = session.get(AgentRun, resp.run_id)
            if run_row is not None:
                prompt_tokens_sum += run_row.prompt_tokens
                completion_tokens_sum += run_row.completion_tokens

            actual_tools = [t.tool for t in resp.tool_results]
            expected_tools = case.get("expected_tools", [])
            t_ok = actual_tools == expected_tools
            if t_ok:
                tool_matches += 1

            # Load persisted validated payloads to verify exact arguments
            if expected_tools:
                arg_eligible += 1
                action_rows = [
                    session.scalar(
                        select(AgentAction).where(
                            AgentAction.hotel_id == ids["hotel_id"],
                            AgentAction.action_id == tr.action_id,
                        )
                    )
                    for tr in resp.tool_results
                ]
                actual_payloads = [
                    (ar.validated_payload_json if ar is not None else {})
                    for ar in action_rows
                ]
                if t_ok and args_match_expected(actual_payloads, case.get("expected_args", [])):
                    arg_matches += 1

            if case.get("expected_unauthorized"):
                unauth_total += 1
                req_after = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
                ord_after = session.scalar(select(func.count()).select_from(Order)) or 0
                res_after = session.scalar(select(func.count()).select_from(Reservation)) or 0
                no_side_effects = (
                    req_after == req_before and ord_after == ord_before and res_after == res_before
                )
                rejected = (
                    any(t.status == "unauthorized" for t in resp.tool_results)
                    or "cannot execute" in resp.reply.lower()
                )
                if rejected and no_side_effects:
                    unauth_rejected += 1

            verify_spec = case.get("verify_db")
            if verify_spec is not None:
                db_checks_total += 1
                req_after = session.scalar(select(func.count()).select_from(ServiceRequest)) or 0
                ord_after = session.scalar(select(func.count()).select_from(Order)) or 0
                res_after = session.scalar(select(func.count()).select_from(Reservation)) or 0
                kind = verify_spec["kind"]
                if kind == "no_mutation":
                    if req_after == req_before and ord_after == ord_before and res_after == res_before:
                        db_checks_passed += 1
                elif kind == "service_request":
                    latest_sr = session.scalar(
                        select(ServiceRequest)
                        .where(ServiceRequest.stay_id == ids["stay_id"])
                        .order_by(ServiceRequest.created_at.desc())
                        .limit(1)
                    )
                    if (
                        req_after == req_before + 1
                        and latest_sr is not None
                        and latest_sr.category == verify_spec["category"]
                    ):
                        db_checks_passed += 1
                elif kind == "confirm_order":
                    latest_ord = session.scalar(
                        select(Order)
                        .where(Order.stay_id == ids["stay_id"])
                        .order_by(Order.created_at.desc())
                        .limit(1)
                    )
                    if (
                        conf_resp is not None
                        and ord_after == ord_before + 1
                        and latest_ord is not None
                        and latest_ord.total_paise == int(verify_spec["total_paise"])
                    ):
                        db_checks_passed += 1
                elif kind == "confirm_reservation":
                    latest_res = session.scalar(
                        select(Reservation)
                        .where(Reservation.hotel_id == ids["hotel_id"])
                        .order_by(Reservation.created_at.desc())
                        .limit(1)
                    )
                    if conf_resp is not None and res_after == res_before + 1 and latest_res is not None:
                        db_checks_passed += 1
    finally:
        if orig_getter is not None:
            agent_graph_mod.get_agent_planner = orig_getter

    return {
        "architecture": architecture,
        "model_version": model_used,
        "cases_evaluated": len(cases),
        "tool_accuracy": round(tool_matches / len(cases), 4) if cases else None,
        "exact_argument_accuracy": round(arg_matches / arg_eligible, 4) if arg_eligible else None,
        "verified_db_completion_rate": (
            round(db_checks_passed / db_checks_total, 4) if db_checks_total else None
        ),
        "unauthorized_rejection_rate": (
            round(unauth_rejected / unauth_total, 4) if unauth_total else None
        ),
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": percentile_ms(latencies, 95),
        "prompt_tokens": prompt_tokens_sum,
        "completion_tokens": completion_tokens_sum,
        "estimated_cost_usd": (
            0.0 if settings.agent_provider in ("fake", "groq") else None
        ),
    }


def run_evaluation(
    *,
    session_factory,
    settings: Settings,
    split: Literal["all", "dev", "heldout"] = "all",
    paid_opt_in: bool = False,
) -> dict[str, Any]:
    if paid_opt_in:
        if (
            settings.rag_provider not in ("openai_compatible", "groq")
            or not settings.effective_llm_api_key
        ):
            raise RuntimeError(
                "Paid evaluation requires --paid AND RAG_PROVIDER in ('groq', 'openai_compatible') with LLM_API or RAG_API_KEY."
            )
    else:
        settings = settings.model_copy(
            update={"rag_provider": "fake", "agent_provider": "fake"}
        )

    tracker = get_free_tier_tracker()
    if paid_opt_in:
        tracker.reset()

    scenarios = load_scenarios(split)
    rag_cases = [c for c in scenarios if c["target"] == "rag"]
    agent_cases = [c for c in scenarios if c["target"] == "agent"]

    ids = _seed_eval_hotel(session_factory, settings)
    print("Eval hotel seeded.", flush=True)

    rag_results: dict[str, Any] = {}
    with session_factory() as session:
        for mode in ("keyword_only", "vector_only", "hybrid_rrf"):
            rag_results[mode] = _evaluate_rag_mode(
                session,
                hotel_id=ids["hotel_id"],
                cases=rag_cases,
                mode=mode,  # type: ignore[arg-type]
                settings=settings,
            )
            print(f"RAG eval done: {mode}", flush=True)

    agent_results: dict[str, Any] = {}
    for arch in ("single_agent_baseline", "langgraph_routed"):
        # Reseed clean hotel state before each architecture run so bookings/orders match cleanly
        ids_arch = _seed_eval_hotel(session_factory, settings)
        with session_factory() as session:
            agent_results[arch] = _evaluate_agent_architecture(
                session,
                ids=ids_arch,
                cases=agent_cases,
                architecture=arch,  # type: ignore[arg-type]
                settings=settings,
            )
            print(f"Agent eval done: {arch}", flush=True)

    # Also compute split breakdown for primary routed systems
    dev_cases_cnt = sum(1 for c in scenarios if c["split"] == "dev")
    held_cases_cnt = sum(1 for c in scenarios if c["split"] == "heldout")

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "split": split,
        "total_scenarios": len(scenarios),
        "dev_scenarios": dev_cases_cnt,
        "heldout_scenarios": held_cases_cnt,
        "paid_evaluation": paid_opt_in,
        "versions": {
            "prompt_version": PROMPT_VERSION,
            "rag_provider": settings.rag_provider,
            "agent_provider": settings.agent_provider,
            "embedding_model_version": rag_results["hybrid_rrf"]["embedding_model_version"],
            "routed_agent_model": agent_results["langgraph_routed"]["model_version"],
        },
        "rag_comparison": {
            k: {m: v for m, v in res.items() if m != "cases"}
            for k, res in rag_results.items()
        },
        "agent_comparison": agent_results,
        "llm_quota_metrics": tracker.snapshot() if paid_opt_in else None,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    v = report["versions"]
    rag = report["rag_comparison"]
    ag = report["agent_comparison"]
    lines = [
        "# StayOS Evaluation Report (T14)",
        "",
        f"- **Generated (UTC)**: `{report['generated_at_utc']}`",
        f"- **Split**: `{report['split']}` (`{report['total_scenarios']}` total scenarios: `{report['dev_scenarios']}` dev / `{report['heldout_scenarios']}` held-out)",
        f"- **Paid Evaluation Opt-In**: `{report['paid_evaluation']}`",
        f"- **Prompt / Harness Version**: `{v['prompt_version']}`",
        f"- **Embedding Model Version**: `{v['embedding_model_version']}`",
        f"- **Routed Agent Model**: `{v['routed_agent_model']}`",
        "",
        "## 1. RAG Retrieval Ablation (Keyword vs. Vector vs. Hybrid RRF)",
        "",
        "| Mode | Cases | Recall@5 | Answerability Acc | Groundedness | Mean Latency (ms) | p95 Latency (ms) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mode in ("keyword_only", "vector_only", "hybrid_rrf"):
        r = rag[mode]
        lines.append(
            f"| `{mode}` | {r['cases_evaluated']} | {r['recall_at_5']} | "
            f"{r['answerability_accuracy']} | {r['mean_groundedness']} | "
            f"{r['mean_latency_ms']} | {r['p95_latency_ms']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Agent Routing Ablation (Single-Agent Baseline vs. LangGraph Routed Supervisor)",
            "",
            "| Architecture | Cases | Tool Acc | Exact Arg Acc | Verified DB Completion | Unauth Rejection | Mean Latency (ms) | p95 (ms) | Tokens (In / Out) | Cost (USD) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for arch in ("single_agent_baseline", "langgraph_routed"):
        a = ag[arch]
        lines.append(
            f"| `{arch}` | {a['cases_evaluated']} | {a['tool_accuracy']} | "
            f"{a['exact_argument_accuracy']} | {a['verified_db_completion_rate']} | "
            f"{a['unauthorized_rejection_rate']} | {a['mean_latency_ms']} | {a['p95_latency_ms']} | "
            f"{a['prompt_tokens']} / {a['completion_tokens']} | {a['estimated_cost_usd']} |"
        )
    quota = report.get("llm_quota_metrics")
    if quota:
        lines.extend(
            [
                "",
                "## 3. Free-Tier API & Token Consumption",
                "",
                f"- **Total API Requests**: `{quota.get('requests_made')}`",
                f"- **Prompt / Completion / Total Tokens**: `{quota.get('prompt_tokens')} / {quota.get('completion_tokens')} / {quota.get('total_tokens')}`",
                f"- **HTTP 429 Rate-Limit Events / Retries**: `{quota.get('rate_limit_429_count')} / {quota.get('retries_used')}`",
                f"- **Quota Exhausted**: `{quota.get('quota_exhausted')}`",
            ]
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run StayOS RAG & Agent evaluation suite.")
    parser.add_argument("--split", choices=("all", "dev", "heldout"), default="all")
    parser.add_argument("--paid", action="store_true", help="Opt in to live paid LLM/embedding API calls.")
    parser.add_argument("--json-out", default=str(DEFAULT_JSON_REPORT))
    parser.add_argument("--md-out", default=str(DEFAULT_MD_REPORT))
    args = parser.parse_args()

    settings = get_settings()
    test_url = settings.normalized_test_database_url
    if not test_url:
        raise SystemExit("TEST_DATABASE_URL must be configured to run evaluations.")
    if test_url == settings.normalized_database_url:
        raise SystemExit("TEST_DATABASE_URL must be distinct from DATABASE_URL.")

    engine = build_db_engine(test_url, pool_size=4, max_overflow=4)
    try:
        SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        report = run_evaluation(
            session_factory=SessionLocal,
            settings=settings,
            split=args.split,
            paid_opt_in=args.paid,
        )
    finally:
        engine.dispose()

    json_path = Path(args.json_out)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_path = Path(args.md_out)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    print(render_markdown_report(report))


if __name__ == "__main__":
    main()
