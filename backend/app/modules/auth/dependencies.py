from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.modules.auth.jwt import AuthenticatedUser, verify_jwt_token
from app.modules.auth.models import Membership
from app.modules.auth.service import get_active_membership

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class HotelContext:
    user: AuthenticatedUser
    membership: Membership
    hotel_id: uuid.UUID
    role: str


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise AppError(401, "unauthenticated", "Authentication required")
    return verify_jwt_token(credentials.credentials)


def require_hotel_membership(
    allowed_roles: tuple[str, ...] | None = None,
) -> Callable[..., HotelContext]:
    def dependency(
        hotel_id: uuid.UUID,
        user: AuthenticatedUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> HotelContext:
        membership = get_active_membership(
            db, hotel_id=hotel_id, auth_user_id=user.user_id
        )
        if membership is None:
            # Return 404 to prevent leaking existence of other tenants' hotel IDs.
            raise AppError(404, "not_found", "Hotel not found")
        if allowed_roles is not None and membership.role not in allowed_roles:
            raise AppError(403, "forbidden", "Insufficient permissions for this hotel")
        return HotelContext(
            user=user,
            membership=membership,
            hotel_id=hotel_id,
            role=membership.role,
        )

    return dependency
