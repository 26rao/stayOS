from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.operations.schemas import (
    GuestServiceRequestCreate,
    ServiceRequestListResponse,
    ServiceRequestOut,
    StaffTaskListResponse,
    StaffTaskOut,
    TaskAssignRequest,
    TaskDepartmentLiteral,
    TaskStatusLiteral,
    TaskTransitionRequest,
)
from app.modules.operations.service import (
    assign_staff_task,
    create_guest_service_request,
    list_guest_service_requests,
    list_hotel_tasks,
    transition_staff_task,
)
from app.modules.stays.dependencies import get_current_guest
from app.modules.stays.schemas import GuestMeOut

router = APIRouter(tags=["operations"])


@router.post(
    "/guest/requests",
    response_model=ServiceRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def post_guest_request(
    payload: GuestServiceRequestCreate,
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> ServiceRequestOut:
    return create_guest_service_request(
        db,
        hotel_id=guest.hotel_id,
        stay_id=guest.stay_id,
        payload=payload,
    )


@router.get("/guest/requests", response_model=ServiceRequestListResponse)
def get_guest_requests(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> ServiceRequestListResponse:
    return list_guest_service_requests(
        db,
        hotel_id=guest.hotel_id,
        stay_id=guest.stay_id,
        limit=limit,
        offset=offset,
    )


@router.get("/hotels/{hotel_id}/tasks", response_model=StaffTaskListResponse)
def get_hotel_tasks(
    department: TaskDepartmentLiteral | None = Query(default=None),
    task_status: TaskStatusLiteral | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership()),
    db: Session = Depends(get_db),
) -> StaffTaskListResponse:
    return list_hotel_tasks(
        db,
        hotel_id=ctx.hotel_id,
        actor_role=ctx.role,
        department_filter=department,
        status_filter=task_status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hotels/{hotel_id}/tasks/{task_id}/assign",
    response_model=StaffTaskOut,
)
def post_assign_task(
    task_id: uuid.UUID,
    payload: TaskAssignRequest | None = None,
    ctx: HotelContext = Depends(
        require_hotel_membership(
            ("owner", "manager", "reception", "housekeeping", "maintenance")
        )
    ),
    db: Session = Depends(get_db),
) -> StaffTaskOut:
    return assign_staff_task(
        db,
        hotel_id=ctx.hotel_id,
        task_id=task_id,
        actor_membership=ctx.membership,
        membership_id=payload.membership_id if payload is not None else None,
    )


@router.post(
    "/hotels/{hotel_id}/tasks/{task_id}/transition",
    response_model=StaffTaskOut,
)
def post_transition_task(
    task_id: uuid.UUID,
    payload: TaskTransitionRequest,
    ctx: HotelContext = Depends(
        require_hotel_membership(
            ("owner", "manager", "reception", "housekeeping", "maintenance")
        )
    ),
    db: Session = Depends(get_db),
) -> StaffTaskOut:
    return transition_staff_task(
        db,
        hotel_id=ctx.hotel_id,
        task_id=task_id,
        actor_membership=ctx.membership,
        target_status=payload.target_status,
    )
