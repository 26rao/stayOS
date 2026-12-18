"""Add opt-in extra-bed inventory and a configurable maximum stay."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hotels", sa.Column("extra_bed_stock", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("hotels", sa.Column("max_stay_nights", sa.Integer(), nullable=False, server_default="90"))
    op.create_check_constraint(op.f("ck_hotels_extra_bed_stock_valid"), "hotels", "extra_bed_stock BETWEEN 0 AND 100")
    op.create_check_constraint(op.f("ck_hotels_max_stay_nights_valid"), "hotels", "max_stay_nights BETWEEN 1 AND 365")
    op.add_column("room_types", sa.Column("maximum_occupancy", sa.Integer()))
    op.add_column("room_types", sa.Column("extra_bed_limit", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("room_types", sa.Column("extra_bed_rate_paise", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint(op.f("ck_room_types_extra_bed_policy_valid"), "room_types", "extra_bed_limit BETWEEN 0 AND 19 AND extra_bed_rate_paise >= 0")
    op.create_check_constraint(op.f("ck_room_types_maximum_occupancy_valid"), "room_types", "(maximum_occupancy IS NULL AND extra_bed_limit = 0) OR (maximum_occupancy IS NOT NULL AND maximum_occupancy BETWEEN capacity AND 20)")
    op.add_column("reservations", sa.Column("extra_beds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("reservations", sa.Column("extra_bed_rate_snapshot", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint(op.f("ck_reservations_extra_bed_snapshot_valid"), "reservations", "extra_beds BETWEEN 0 AND 19 AND extra_bed_rate_snapshot >= 0")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_reservations_extra_bed_snapshot_valid"), "reservations", type_="check")
    op.drop_column("reservations", "extra_bed_rate_snapshot")
    op.drop_column("reservations", "extra_beds")
    op.drop_constraint(op.f("ck_room_types_maximum_occupancy_valid"), "room_types", type_="check")
    op.drop_constraint(op.f("ck_room_types_extra_bed_policy_valid"), "room_types", type_="check")
    op.drop_column("room_types", "extra_bed_rate_paise")
    op.drop_column("room_types", "extra_bed_limit")
    op.drop_column("room_types", "maximum_occupancy")
    op.drop_constraint(op.f("ck_hotels_max_stay_nights_valid"), "hotels", type_="check")
    op.drop_constraint(op.f("ck_hotels_extra_bed_stock_valid"), "hotels", type_="check")
    op.drop_column("hotels", "max_stay_nights")
    op.drop_column("hotels", "extra_bed_stock")
