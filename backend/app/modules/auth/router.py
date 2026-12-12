from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.jwt import AuthenticatedUser
from app.modules.auth.schemas import MeResponse
from app.modules.auth.service import get_user_memberships

router = APIRouter(tags=["auth"])


@router.get("/me", response_model=MeResponse)
def read_me(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MeResponse:
    memberships = get_user_memberships(db, user.user_id)
    return MeResponse(
        user_id=user.user_id,
        email=user.email,
        memberships=memberships,
    )
