"""Link existing room reservations to atomic group bookings."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "booking_groups",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("hotel_id", sa.UUID(), sa.ForeignKey("hotels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booking_reference", sa.String(24), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("arrival_date", sa.Date(), nullable=False),
        sa.Column("departure_date", sa.Date(), nullable=False),
        sa.Column("guests_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("id", "hotel_id", name="uq_booking_groups_id_hotel"),
        sa.UniqueConstraint("hotel_id", "booking_reference", name="uq_booking_groups_hotel_ref"),
        sa.UniqueConstraint("hotel_id", "idempotency_key", name="uq_booking_groups_hotel_key"),
        sa.CheckConstraint("departure_date > arrival_date", name=op.f("ck_booking_groups_departure_after_arrival")),
        sa.CheckConstraint("guests_count BETWEEN 1 AND 20", name=op.f("ck_booking_groups_guests_valid")),
    )
    op.create_index("ix_booking_groups_hotel_id", "booking_groups", ["hotel_id"])
    op.add_column("reservations", sa.Column("booking_group_id", sa.UUID(), nullable=True))
    op.create_index("ix_reservations_booking_group_id", "reservations", ["booking_group_id"])
    op.create_foreign_key("fk_reservations_booking_group_hotel", "reservations", "booking_groups", ["booking_group_id", "hotel_id"], ["id", "hotel_id"], ondelete="RESTRICT")


def downgrade() -> None:
    op.drop_constraint("fk_reservations_booking_group_hotel", "reservations", type_="foreignkey")
    op.drop_index("ix_reservations_booking_group_id", table_name="reservations")
    op.drop_column("reservations", "booking_group_id")
    op.drop_table("booking_groups")
