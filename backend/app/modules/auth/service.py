from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.models import STAFF_ROLES, Membership
from app.modules.auth.schemas import MembershipSummary
from app.modules.hotels.models import Hotel


def get_user_memberships(
    session: Session, auth_user_id: uuid.UUID
) -> list[MembershipSummary]:
    rows = session.execute(
        select(Membership, Hotel)
        .join(Hotel, Hotel.id == Membership.hotel_id)
        .where(
            Membership.auth_user_id == auth_user_id,
            Membership.active.is_(True),
            Hotel.active.is_(True),
        )
        .order_by(Hotel.name.asc())
    ).all()
    return [
        MembershipSummary(
            hotel_id=hotel.id,
            hotel_name=hotel.name,
            hotel_slug=hotel.slug,
            hotel_timezone=hotel.timezone,
            role=membership.role,
        )
        for membership, hotel in rows
    ]


def get_active_membership(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    auth_user_id: uuid.UUID,
) -> Membership | None:
    return session.scalar(
        select(Membership)
        .join(Hotel, Hotel.id == Membership.hotel_id)
        .where(
            Membership.hotel_id == hotel_id,
            Membership.auth_user_id == auth_user_id,
            Membership.active.is_(True),
            Hotel.active.is_(True),
        )
    )


def onboard_hotel_member(
    session: Session,
    *,
    hotel_slug: str,
    auth_user_id: uuid.UUID,
    role: str = "owner",
) -> Membership:
    """Controlled idempotent onboarding of a staff/owner membership for a hotel."""
    if role not in STAFF_ROLES:
        raise AppError(400, "invalid_role", f"Unsupported staff role: {role}")

    hotel = session.scalar(select(Hotel).where(Hotel.slug == hotel_slug))
    if hotel is None:
        raise AppError(404, "not_found", f"Hotel '{hotel_slug}' not found")

    membership = session.scalar(
        select(Membership).where(
            Membership.hotel_id == hotel.id,
            Membership.auth_user_id == auth_user_id,
        )
    )
    if membership is None:
        membership = Membership(
            hotel_id=hotel.id,
            auth_user_id=auth_user_id,
            role=role,
            active=True,
        )
        session.add(membership)
    else:
        membership.role = role
        membership.active = True

    session.commit()
    session.refresh(membership)
    return membership
