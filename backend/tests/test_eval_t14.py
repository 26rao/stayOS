from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app.core.config import Settings
from evaluations.runner.run_eval import (
    load_scenarios,
    render_markdown_report,
    run_evaluation,
)


def test_eval_dataset_separation_and_paid_opt_in_guard() -> None:
    dev = load_scenarios("dev")
    held = load_scenarios("heldout")
    assert len(dev) + len(held) >= 50
    assert len(dev) >= 25
    assert len(held) >= 25

    dev_ids = {c["id"] for c in dev}
    held_ids = {c["id"] for c in held}
    assert dev_ids.isdisjoint(held_ids)

    all_cats = {c["category"] for c in dev + held}
    assert {
        "retrieval",
        "answerability",
        "tool_selection",
        "arguments",
        "multi_intent",
        "permissions",
        "failures",
    }.issubset(all_cats)

    # Paid evaluations must fail fast unless explicitly configured with live provider + key
    fake_settings = Settings(rag_provider="fake", rag_api_key="")
    with pytest.raises(RuntimeError, match="Paid evaluation requires"):
        run_evaluation(
            session_factory=lambda: None,
            settings=fake_settings,
            split="dev",
            paid_opt_in=True,
        )


def test_deterministic_evaluation_runner_generates_real_report(
    migrated_test_engine,
) -> None:
    test_settings = Settings(
        rag_provider="fake",
        agent_provider="fake",
        agent_max_tool_calls=8,
        agent_timeout_seconds=15.0,
    )
    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    report = run_evaluation(
        session_factory=SessionLocal,
        settings=test_settings,
        split="all",
        paid_opt_in=False,
    )
    assert report["total_scenarios"] >= 50
    assert report["dev_scenarios"] >= 25
    assert report["heldout_scenarios"] >= 25
    assert report["paid_evaluation"] is False

    rag = report["rag_comparison"]
    for mode in ("keyword_only", "vector_only", "hybrid_rrf"):
        assert rag[mode]["recall_at_5"] >= 0.9
        assert rag[mode]["answerability_accuracy"] >= 0.9
        assert rag[mode]["mean_groundedness"] >= 0.85

    ag = report["agent_comparison"]
    routed = ag["langgraph_routed"]
    baseline = ag["single_agent_baseline"]
    assert routed["tool_accuracy"] > baseline["tool_accuracy"]
    assert routed["verified_db_completion_rate"] > baseline["verified_db_completion_rate"]
    assert routed["unauthorized_rejection_rate"] == 1.0
    assert routed["tool_accuracy"] == 1.0
    assert routed["exact_argument_accuracy"] == 1.0

    md = render_markdown_report(report)
    assert "RAG Retrieval Ablation" in md
    assert "Agent Routing Ablation" in md
    assert report["versions"]["embedding_model_version"] in md

    # Persist latest reproducible artifacts cleanly during verification
    json_path = _REPO_ROOT / "evaluations" / "reports" / "latest_report.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_path = _REPO_ROOT / "docs" / "evaluation_report.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
