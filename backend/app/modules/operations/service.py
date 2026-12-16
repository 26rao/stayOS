from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.models import Membership
from app.modules.hotels.models import Room
from app.modules.operations.models import (
    CATEGORY_TO_DEPARTMENT,
    ServiceRequest,
    StaffTask,
)
from app.modules.operations.schemas import (
    GuestServiceRequestCreate,
    ServiceRequestListResponse,
    ServiceRequestOut,
    StaffTaskListResponse,
    StaffTaskOut,
)
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.stays.models import Stay

PRIORITY_SLA_MINUTES: dict[str, int] = {
    "urgent": 15,
    "high": 30,
    "normal": 60,
    "low": 180,
}

ALLOWED_TASK_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"assigned"},
    "assigned": {"in_progress"},
    "in_progress": {"completed"},
    "completed": set(),
}


def select_assignee_membership_id(
    session: Session, *, hotel_id: uuid.UUID, department: str
) -> uuid.UUID | None:
    """Select active eligible staff member with fewest open tasks (deterministic tie-break)."""
    open_task_join = (
        (StaffTask.assigned_membership_id == Membership.id)
        & (StaffTask.hotel_id == Membership.hotel_id)
        & (StaffTask.status.in_(("assigned", "in_progress")))
    )
    row = session.execute(
        select(Membership.id)
        .outerjoin(StaffTask, open_task_join)
        .where(
            Membership.hotel_id == hotel_id,
            Membership.active.is_(True),
            Membership.role == department,
        )
        .group_by(Membership.id, Membership.created_at)
        .order_by(
            func.count(StaffTask.id).asc(),
            Membership.created_at.asc(),
            Membership.id.asc(),
        )
        .limit(1)
    ).first()
    return row[0] if row is not None else None


def _to_request_out(
    req: ServiceRequest, *, room_number: str, task: StaffTask | None
) -> ServiceRequestOut:
    dept = CATEGORY_TO_DEPARTMENT[req.category]
    return ServiceRequestOut(
        id=req.id,
        hotel_id=req.hotel_id,
        stay_id=req.stay_id,
        room_number=room_number,
        category=req.category,  # type: ignore[arg-type]
        department=dept,  # type: ignore[arg-type]
        description=req.description,
        priority=req.priority,  # type: ignore[arg-type]
        status=req.status,
        task_id=task.id if task is not None else None,
        task_status=task.status if task is not None else None,  # type: ignore[arg-type]
        due_at=req.due_at,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _to_task_out(task: StaffTask, *, room_number: str) -> StaffTaskOut:
    return StaffTaskOut(
        id=task.id,
        hotel_id=task.hotel_id,
        request_id=task.request_id,
        room_id=task.room_id,
        room_number=room_number,
        assigned_membership_id=task.assigned_membership_id,
        department=task.department,  # type: ignore[arg-type]
        title=task.title,
        status=task.status,  # type: ignore[arg-type]
        due_at=task.due_at,
        accepted_at=task.accepted_at,
        completed_at=task.completed_at,
        escalated_at=task.escalated_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def create_guest_service_request(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    payload: GuestServiceRequestCreate,
) -> ServiceRequestOut:
    stay_row = session.execute(
        select(Stay, Room.number)
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
        .where(
            Stay.id == stay_id,
            Stay.hotel_id == hotel_id,
            Stay.checked_out_at.is_(None),
        )
    ).first()
    if stay_row is None:
        raise AppError(401, "unauthenticated", "Active stay is required")
    stay, room_number = stay_row

    description = payload.description.strip()
    if not description:
        raise AppError(400, "invalid_description", "description cannot be blank")

    department = CATEGORY_TO_DEPARTMENT[payload.category]
    now_utc = datetime.now(timezone.utc)
    due_at = now_utc + timedelta(minutes=PRIORITY_SLA_MINUTES[payload.priority])

    assignee_id = select_assignee_membership_id(
        session, hotel_id=hotel_id, department=department
    )
    req_status = "assigned" if assignee_id is not None else "open"
    task_status = "assigned" if assignee_id is not None else "pending"

    req = ServiceRequest(
        hotel_id=hotel_id,
        stay_id=stay.id,
        category=payload.category,
        description=description,
        priority=payload.priority,
        status=req_status,
        due_at=due_at,
    )
    session.add(req)
    session.flush()

    task = StaffTask(
        hotel_id=hotel_id,
        request_id=req.id,
        room_id=stay.room_id,
        assigned_membership_id=assignee_id,
        department=department,
        title=f"{payload.category.title()}: {description[:110]}",
        status=task_status,
        due_at=due_at,
    )
    session.add(task)
    session.flush()
    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="task.created",
        entity_id=task.id,
        stay_id=stay.id,
        version=1,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(req)
    session.refresh(task)
    return _to_request_out(req, room_number=room_number, task=task)


def list_guest_service_requests(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> ServiceRequestListResponse:
    base_stmt = (
        select(ServiceRequest, Room.number, StaffTask)
        .join(
            Stay,
            (Stay.id == ServiceRequest.stay_id)
            & (Stay.hotel_id == ServiceRequest.hotel_id),
        )
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
        .outerjoin(
            StaffTask,
            (StaffTask.request_id == ServiceRequest.id)
            & (StaffTask.hotel_id == ServiceRequest.hotel_id),
        )
        .where(
            ServiceRequest.hotel_id == hotel_id,
            ServiceRequest.stay_id == stay_id,
        )
    )
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.execute(
        base_stmt.order_by(ServiceRequest.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ServiceRequestListResponse(
        items=[
            _to_request_out(req, room_number=room_num, task=task)
            for req, room_num, task in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_hotel_tasks(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    actor_role: str,
    department_filter: str | None = None,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> StaffTaskListResponse:
    base_stmt = (
        select(StaffTask, Room.number)
        .join(
            Room,
            (Room.id == StaffTask.room_id) & (Room.hotel_id == StaffTask.hotel_id),
        )
        .where(StaffTask.hotel_id == hotel_id)
    )
    # Department staff default to their own department queue.
    effective_dept = department_filter
    if actor_role in ("housekeeping", "maintenance"):
        if department_filter is not None and department_filter != actor_role:
            raise AppError(
                403,
                "forbidden",
                f"{actor_role} staff cannot inspect {department_filter} tasks",
            )
        effective_dept = actor_role

    if effective_dept is not None:
        base_stmt = base_stmt.where(StaffTask.department == effective_dept)
    if status_filter is not None:
        base_stmt = base_stmt.where(StaffTask.status == status_filter)

    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.execute(
        base_stmt.order_by(StaffTask.due_at.asc(), StaffTask.created_at.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return StaffTaskListResponse(
        items=[_to_task_out(task, room_number=room_num) for task, room_num in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def assign_staff_task(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    task_id: uuid.UUID,
    actor_membership: Membership,
    membership_id: uuid.UUID | None = None,
) -> StaffTaskOut:
    row = session.execute(
        select(StaffTask, Room.number)
        .join(
            Room,
            (Room.id == StaffTask.room_id) & (Room.hotel_id == StaffTask.hotel_id),
        )
        .where(StaffTask.id == task_id, StaffTask.hotel_id == hotel_id)
        .with_for_update(of=StaffTask)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Task not found")
    task, room_number = row

    if task.status == "completed":
        raise AppError(409, "invalid_transition", "Cannot assign a completed task")

    if actor_membership.role in ("housekeeping", "maintenance"):
        if task.department != actor_membership.role:
            raise AppError(403, "forbidden", "Cannot assign tasks outside your department")
        if membership_id is not None and membership_id != actor_membership.id:
            raise AppError(403, "forbidden", "Department staff can only self-assign tasks")
        target_id = actor_membership.id
    elif actor_membership.role in ("owner", "manager", "reception"):
        if membership_id is not None:
            target = session.scalar(
                select(Membership).where(
                    Membership.id == membership_id,
                    Membership.hotel_id == hotel_id,
                )
            )
            if target is None:
                raise AppError(404, "not_found", "Target staff membership not found")
            if not target.active:
                raise AppError(409, "inactive_staff", "Target staff member is inactive")
            if target.role != task.department:
                raise AppError(
                    400,
                    "incompatible_department",
                    f"Staff member role '{target.role}' does not match '{task.department}'",
                )
            target_id = target.id
        else:
            target_id = select_assignee_membership_id(
                session, hotel_id=hotel_id, department=task.department
            )
            if target_id is None:
                raise AppError(
                    409,
                    "no_eligible_staff",
                    f"No active '{task.department}' staff available for assignment",
                )
    else:
        raise AppError(403, "forbidden", "Insufficient permissions to assign tasks")

    task.assigned_membership_id = target_id
    if task.status == "pending":
        task.status = "assigned"
    stay_id: uuid.UUID | None = None
    if task.request_id is not None:
        req = session.get(ServiceRequest, task.request_id)
        if req is not None:
            stay_id = req.stay_id
            if req.status == "open":
                req.status = "assigned"

    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="task.assigned",
        entity_id=task.id,
        stay_id=stay_id,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(task)
    return _to_task_out(task, room_number=room_number)


def transition_staff_task(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    task_id: uuid.UUID,
    actor_membership: Membership,
    target_status: str,
) -> StaffTaskOut:
    row = session.execute(
        select(StaffTask, Room.number)
        .join(
            Room,
            (Room.id == StaffTask.room_id) & (Room.hotel_id == StaffTask.hotel_id),
        )
        .where(StaffTask.id == task_id, StaffTask.hotel_id == hotel_id)
        .with_for_update(of=StaffTask)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Task not found")
    task, room_number = row

    if actor_membership.role in ("housekeeping", "maintenance"):
        if task.department != actor_membership.role:
            raise AppError(403, "forbidden", "Cannot update tasks outside your department")
        if task.assigned_membership_id != actor_membership.id:
            raise AppError(
                403, "forbidden", "Task must be assigned to you before updating"
            )
    elif actor_membership.role not in ("owner", "manager", "reception"):
        raise AppError(403, "forbidden", "Insufficient permissions to update tasks")

    allowed = ALLOWED_TASK_TRANSITIONS.get(task.status, set())
    if target_status not in allowed:
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot transition task from '{task.status}' to '{target_status}'",
        )

    now_utc = datetime.now(timezone.utc)
    task.status = target_status
    if target_status == "in_progress" and task.accepted_at is None:
        task.accepted_at = now_utc
    elif target_status == "completed":
        task.completed_at = now_utc

    stay_id: uuid.UUID | None = None
    if task.request_id is not None:
        req = session.get(ServiceRequest, task.request_id)
        if req is not None:
            stay_id = req.stay_id
            req.status = target_status

    # Cleaning completion marks room ready if no blocking maintenance task is open.
    if task.department == "housekeeping" and target_status == "completed":
        room = session.scalar(
            select(Room)
            .where(Room.id == task.room_id, Room.hotel_id == hotel_id)
            .with_for_update()
        )
        if room is not None and room.operational_status == "dirty":
            blocking_maint = session.scalar(
                select(StaffTask.id).where(
                    StaffTask.hotel_id == hotel_id,
                    StaffTask.room_id == task.room_id,
                    StaffTask.department == "maintenance",
                    StaffTask.status != "completed",
                    StaffTask.id != task.id,
                )
            )
            if blocking_maint is None:
                room.operational_status = "ready"

    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="task.transitioned",
        entity_id=task.id,
        stay_id=stay_id,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(task)
    return _to_task_out(task, room_number=room_number)
