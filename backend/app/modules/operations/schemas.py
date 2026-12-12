from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ServiceCategoryLiteral = Literal[
    "housekeeping",
    "towels",
    "cleaning",
    "amenities",
    "maintenance",
    "plumbing",
    "electrical",
    "hvac",
]
PriorityLiteral = Literal["low", "normal", "high", "urgent"]
TaskDepartmentLiteral = Literal["housekeeping", "maintenance"]
TaskStatusLiteral = Literal["pending", "assigned", "in_progress", "completed"]


class GuestServiceRequestCreate(BaseModel):
    category: ServiceCategoryLiteral
    description: str = Field(min_length=1, max_length=500)
    priority: PriorityLiteral = "normal"


class ServiceRequestOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    stay_id: uuid.UUID
    room_number: str
    category: ServiceCategoryLiteral
    department: TaskDepartmentLiteral
    description: str
    priority: PriorityLiteral
    status: str
    task_id: uuid.UUID | None = None
    task_status: TaskStatusLiteral | None = None
    due_at: datetime
    created_at: datetime
    updated_at: datetime


class ServiceRequestListResponse(BaseModel):
    items: list[ServiceRequestOut]
    total: int
    limit: int
    offset: int


class StaffTaskOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    request_id: uuid.UUID | None = None
    room_id: uuid.UUID
    room_number: str
    assigned_membership_id: uuid.UUID | None = None
    department: TaskDepartmentLiteral
    title: str
    status: TaskStatusLiteral
    due_at: datetime
    accepted_at: datetime | None = None
    completed_at: datetime | None = None
    escalated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class StaffTaskListResponse(BaseModel):
    items: list[StaffTaskOut]
    total: int
    limit: int
    offset: int


class TaskAssignRequest(BaseModel):
    membership_id: uuid.UUID | None = None


class TaskTransitionRequest(BaseModel):
    target_status: Literal["assigned", "in_progress", "completed"]
