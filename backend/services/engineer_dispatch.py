"""Priority, capacity and availability aware maintenance-call dispatch."""

import os
import random
from datetime import date, datetime, timedelta

from sqlalchemy import case, or_
from sqlalchemy.orm import Session

from backend.models.request import Request
from backend.models.user import User
from backend.services.maintenance_timeline import record_maintenance_event


TEAM_ROLES = {
    "Biomedical": "BME",
    "Electrical": "Electrical",
    "IT": "IT",
}
TEAM_HOD_ROLES = {
    "Biomedical": "BiomedicalHOD",
    "Electrical": "ElectricalHOD",
    "IT": "ITHOD",
}
ROLE_TEAMS = {
    **{role: team for team, role in TEAM_ROLES.items()},
    **{role: team for team, role in TEAM_HOD_ROLES.items()},
}

BUSY_STATUSES = {
    "Assigned",
    "In Progress",
    "Awaiting Parts",
    "External Service",
    "Calibration",
}

PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def _acceptance_minutes(priority: str | None) -> int:
    defaults = {"Critical": 10, "High": 20, "Medium": 45, "Low": 90}
    key = str(priority or "Medium").title()
    env_key = f"BIOTRACK_{key.upper()}_ACCEPTANCE_MINUTES"
    try:
        fallback = os.getenv("BIOTRACK_CRITICAL_ACCEPTANCE_MINUTES", "10") if key == "Critical" else str(defaults.get(key, 45))
        return max(1, min(int(os.getenv(env_key, fallback)), 1440))
    except (TypeError, ValueError):
        return defaults.get(key, 45)


def _hod_action_minutes() -> int:
    try:
        return max(1, min(int(os.getenv("BIOTRACK_HOD_ACTION_MINUTES", "20")), 1440))
    except (TypeError, ValueError):
        return 20


def hod_response_deadline(now: datetime | None = None) -> datetime:
    return (now or datetime.now()) + timedelta(minutes=_hod_action_minutes())


def team_for_engineer(user: User) -> str | None:
    return {role: team for team, role in TEAM_ROLES.items()}.get(user.role)


def team_for_engineering_role(user: User) -> str | None:
    return ROLE_TEAMS.get(user.role)


def ensure_escalation_deadline(request: Request, now: datetime | None = None) -> None:
    """Start the response timer without resetting an already-running deadline."""
    if request.accepted_at is not None or request.assignment_due_at is not None or request.escalation_due_at is not None:
        return
    base = request.assigned_at or request.call_received_datetime or now or datetime.now()
    request.assignment_due_at = base + timedelta(minutes=_acceptance_minutes(request.priority))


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
    request.assignment_due_at = now + timedelta(minutes=_acceptance_minutes(request.priority))
    request.escalation_due_at = None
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
            ensure_escalation_deadline(request)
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
    """Escalate unaccepted calls through team HOD and then administrator."""
    now = datetime.now()
    query = db.query(Request).filter(
        Request.status.in_(("Open", "Assigned")),
        Request.accepted_at.is_(None),
        or_(
            (Request.assignment_due_at.is_not(None) & (Request.assignment_due_at <= now)),
            (Request.escalation_due_at.is_not(None) & (Request.escalation_due_at <= now)),
        ),
    )
    if service_team:
        query = query.filter(Request.service_team == service_team)
    if db.get_bind().dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    results: list[dict] = []
    for request in query.all():
        previous_name = request.assigned_to_name or request.assigned_to_username or "No engineer"
        level = int(request.escalation_level or 0)
        hod_role = TEAM_HOD_ROLES.get(request.service_team)
        active_hods = db.query(User).filter(User.role == hod_role, User.is_active.is_(True)).count() if hod_role else 0
        if level <= 0 and active_hods:
            request.escalation_level = 1
            request.hod_escalated_at = now
            request.assignment_due_at = None
            request.escalation_due_at = hod_response_deadline(now)
            request.escalation_count = int(request.escalation_count or 0) + 1
            request.last_escalated_at = now
            record_maintenance_event(db, request, "hod_escalated", None, f"{previous_name} did not accept in time. Forwarded to the {request.service_team} HOD.", now)
            outcome = f"Forwarded to {request.service_team} HOD."
            target = "HOD"
        else:
            request.escalation_level = 2
            request.admin_escalated_at = now
            request.assignment_due_at = None
            request.escalation_due_at = None
            request.escalation_count = int(request.escalation_count or 0) + 1
            request.last_escalated_at = now
            note = "No active team HOD is configured." if level <= 0 and not active_hods else "The HOD response window expired without engineer acceptance."
            record_maintenance_event(db, request, "admin_escalated", None, f"{note} Forwarded to the administrator.", now)
            outcome = "Forwarded to administrator."
            target = "Administrator"
        results.append({
            "ticket": request.ticket_number,
            "previous_engineer": previous_name,
            "replacement": None,
            "escalated_to": target,
            "level": request.escalation_level,
            "requires_head_action": request.escalation_level == 1,
            "requires_admin_action": request.escalation_level == 2,
            "outcome": outcome,
        })
    return results
