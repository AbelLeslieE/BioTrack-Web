"""Priority, capacity and availability aware maintenance-call dispatch."""

import os
import random
from datetime import date, datetime, timedelta

from sqlalchemy import case
from sqlalchemy.orm import Session

from backend.models.request import Request
from backend.models.user import User
from backend.services.maintenance_timeline import record_maintenance_event


TEAM_ROLES = {
    "Biomedical": "BME",
    "Electrical": "Electrical",
    "IT": "IT",
}

BUSY_STATUSES = {
    "Assigned",
    "In Progress",
    "Awaiting Parts",
    "External Service",
    "Calibration",
}

PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def _critical_acceptance_minutes() -> int:
    try:
        return max(1, min(int(os.getenv("BIOTRACK_CRITICAL_ACCEPTANCE_MINUTES", "10")), 240))
    except (TypeError, ValueError):
        return 10


def team_for_engineer(user: User) -> str | None:
    return {role: team for team, role in TEAM_ROLES.items()}.get(user.role)


def active_assignments(db: Session, username: str, exclude_request_id: int | None = None):
    query = db.query(Request).filter(
        Request.assigned_to_username == username,
        Request.status.in_(BUSY_STATUSES),
    )
    if exclude_request_id is not None:
        query = query.filter(Request.id != exclude_request_id)
    return query


def _absence_is_active(engineer: User, now: datetime | None = None) -> bool:
    now = now or datetime.now()
    if engineer.unavailable_from and engineer.unavailable_until:
        return engineer.unavailable_from <= now <= engineer.unavailable_until
    return engineer.unavailable_on == date.today()


def engineer_availability(
    db: Session,
    engineer: User,
    exclude_request_id: int | None = None,
) -> dict:
    absent = _absence_is_active(engineer)
    active = active_assignments(db, engineer.username, exclude_request_id).order_by(
        Request.call_received_datetime.asc(), Request.id.asc()
    ).all()
    capacity = max(1, int(engineer.dispatch_capacity or 1))
    status = "Absent" if absent else "At capacity" if len(active) >= capacity else "Available"
    return {
        "status": status,
        "available": not absent and len(active) < capacity,
        "absent_today": absent,
        "absence_type": engineer.availability_type or "",
        "unavailable_from": engineer.unavailable_from,
        "unavailable_until": engineer.unavailable_until,
        "note": (engineer.availability_note or "") if absent else "",
        "active_calls": len(active),
        "capacity": capacity,
        "remaining_capacity": max(0, capacity - len(active)),
        "active_ticket": active[0].ticket_number if active else "",
    }


def mark_assigned(request: Request, engineer: User, db: Session, note: str | None = None) -> None:
    now = datetime.now()
    request.assigned_to_username = engineer.username
    request.assigned_to_name = engineer.name or engineer.username
    request.assigned_at = now
    request.accepted_at = None
    request.assignment_count = int(request.assignment_count or 0) + 1
    request.assignment_due_at = (
        now + timedelta(minutes=_critical_acceptance_minutes()) if request.priority == "Critical" else None
    )
    request.status = "Assigned"
    record_maintenance_event(
        db,
        request,
        "engineer_assigned",
        engineer,
        note or f"Automatically assigned to {engineer.name or engineer.username}.",
        now,
    )


def assign_available_engineer(
    db: Session,
    request: Request,
    exclude_usernames: set[str] | None = None,
) -> User | None:
    """Assign the least-loaded eligible engineer, randomising equal workloads."""
    role = TEAM_ROLES.get(request.service_team)
    if not role:
        return None

    excluded = set(exclude_usernames or set())
    if request.escalation_count and request.last_assigned_username:
        excluded.add(request.last_assigned_username)
    query = db.query(User).filter(User.role == role, User.is_active.is_(True))
    if excluded:
        query = query.filter(~User.username.in_(excluded))
    if db.get_bind().dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    eligible: list[tuple[User, int]] = []
    for engineer in query.all():
        availability = engineer_availability(db, engineer, exclude_request_id=request.id)
        if availability["available"]:
            eligible.append((engineer, availability["active_calls"]))
    if not eligible:
        return None

    minimum_workload = min(active_count for _, active_count in eligible)
    least_loaded = [engineer for engineer, active_count in eligible if active_count == minimum_workload]
    engineer = random.SystemRandom().choice(least_loaded)
    mark_assigned(request, engineer, db)
    return engineer


def dispatch_waiting_calls(db: Session, service_team: str) -> list[tuple[Request, User]]:
    """Fill capacity in strict Critical -> High -> Medium -> Low order."""
    priority_rank = case(
        (Request.priority == "Critical", 0),
        (Request.priority == "High", 1),
        (Request.priority == "Medium", 2),
        (Request.priority == "Low", 3),
        else_=4,
    )
    waiting_query = (
        db.query(Request)
        .filter(
            Request.service_team == service_team,
            Request.status == "Open",
            Request.assigned_to_username.is_(None),
        )
        .order_by(priority_rank, Request.call_received_datetime.asc(), Request.id.asc())
    )
    if db.get_bind().dialect.name == "postgresql":
        waiting_query = waiting_query.with_for_update(skip_locked=True)
    waiting = waiting_query.all()
    assigned: list[tuple[Request, User]] = []
    for request in waiting:
        engineer = assign_available_engineer(db, request)
        if not engineer:
            continue
        db.flush()
        assigned.append((request, engineer))
    return assigned


def release_unaccepted_calls_for_active_absences(db: Session) -> list[str]:
    """Return unaccepted calls to the queue when a scheduled absence begins."""
    released: list[str] = []
    engineers = db.query(User).filter(User.role.in_(tuple(TEAM_ROLES.values())), User.is_active.is_(True)).all()
    for engineer in engineers:
        if not _absence_is_active(engineer):
            continue
        calls = active_assignments(db, engineer.username).filter(
            Request.status == "Assigned", Request.accepted_at.is_(None)
        ).all()
        for request in calls:
            record_maintenance_event(
                db,
                request,
                "engineer_reassigned",
                engineer,
                f"Scheduled {engineer.availability_type or 'absence'} began; unaccepted call returned to dispatch.",
            )
            request.last_assigned_username = engineer.username
            request.assigned_to_username = None
            request.assigned_to_name = None
            request.assigned_at = None
            request.assignment_due_at = None
            request.status = "Open"
            released.append(request.ticket_number)
    return released


def escalate_overdue_critical_calls(
    db: Session,
    service_team: str | None = None,
) -> list[dict]:
    """Reassign critical calls whose engineer did not accept before the deadline."""
    now = datetime.now()
    query = db.query(Request).filter(
        Request.priority == "Critical",
        Request.status == "Assigned",
        Request.accepted_at.is_(None),
        Request.assignment_due_at.is_not(None),
        Request.assignment_due_at <= now,
    )
    if service_team:
        query = query.filter(Request.service_team == service_team)
    if db.get_bind().dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    results: list[dict] = []
    for request in query.all():
        previous_username = request.assigned_to_username
        previous_name = request.assigned_to_name or previous_username or "Assigned engineer"
        request.last_assigned_username = previous_username
        request.assigned_to_username = None
        request.assigned_to_name = None
        request.assigned_at = None
        request.assignment_due_at = None
        request.status = "Open"
        request.escalation_count = int(request.escalation_count or 0) + 1
        request.last_escalated_at = now
        record_maintenance_event(
            db,
            request,
            "critical_escalated",
            None,
            f"{previous_name} did not accept within the configured response time.",
            now,
        )
        replacement = assign_available_engineer(
            db, request, {previous_username} if previous_username else set()
        )
        if replacement:
            outcome = f"Reassigned to {replacement.name or replacement.username}."
        else:
            outcome = "No qualified engineer is available; engineering head action is required."
            record_maintenance_event(db, request, "critical_unassigned", None, outcome, now)
        results.append({
            "ticket": request.ticket_number,
            "previous_engineer": previous_name,
            "replacement": (replacement.name or replacement.username) if replacement else None,
            "requires_head_action": replacement is None,
        })
    return results
