from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class AgentRun(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_agent_runs_id_hotel"),
        ForeignKeyConstraint(
            ["stay_id", "hotel_id"],
            ["stays.id", "stays.hotel_id"],
            ondelete="SET NULL",
            name="fk_agent_runs_stay_hotel",
        ),
        CheckConstraint(
            "actor_scope IN ('guest', 'public_booking')",
            name="actor_scope_valid",
        ),
        CheckConstraint(
            "status IN ('completed', 'partial_success', 'needs_clarification', 'awaiting_confirmation', 'failed', 'timed_out')",
            name="status_valid",
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    actor_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    stay_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="completed", server_default="completed"
    )
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    user_message_redacted: Mapped[str] = mapped_column(String(1000), nullable=False)
    assistant_reply: Mapped[str] = mapped_column(Text, nullable=False)
    trace_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )

    actions: Mapped[list["AgentAction"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        overlaps="actions",
    )


class AgentAction(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "agent_actions"
    __table_args__ = (
        UniqueConstraint(
            "hotel_id", "action_id", name="uq_agent_actions_hotel_action_id"
        ),
        ForeignKeyConstraint(
            ["run_id", "hotel_id"],
            ["agent_runs.id", "agent_runs.hotel_id"],
            ondelete="CASCADE",
            name="fk_agent_actions_run_hotel",
        ),
        ForeignKeyConstraint(
            ["stay_id", "hotel_id"],
            ["stays.id", "stays.hotel_id"],
            ondelete="SET NULL",
            name="fk_agent_actions_stay_hotel",
        ),
        CheckConstraint(
            "status IN ('pending_confirmation', 'executed', 'replayed', 'failed', 'unauthorized', 'invalid_argument', 'cancelled')",
            name="status_valid",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    stay_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    action_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    validated_payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    result_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )

    run: Mapped["AgentRun"] = relationship(
        back_populates="actions",
        overlaps="actions",
    )
