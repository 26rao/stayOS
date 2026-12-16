import uuid

from pydantic import BaseModel


class MembershipSummary(BaseModel):
    hotel_id: uuid.UUID
    hotel_name: str
    hotel_slug: str
    hotel_timezone: str
    role: str


class MeResponse(BaseModel):
    user_id: uuid.UUID
    email: str | None = None
    memberships: list[MembershipSummary]
