"""Automatic, team-aware maintenance-call dispatch."""

from datetime import date

from sqlalchemy import func, or_, select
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


def engineer_availability(
    db: Session,
    engineer: User,
    exclude_request_id: int | None = None,
) -> dict:
    absent = engineer.unavailable_on == date.today()
    active = active_assignments(db, engineer.username, exclude_request_id).order_by(
        Request.call_received_datetime.asc(),
        Request.id.asc(),
    ).all()
    status = "Absent" if absent else "Busy" if active else "Available"
    return {
        "status": status,
        "available": status == "Available",
        "absent_today": absent,
        "note": (engineer.availability_note or "") if absent else "",
        "active_calls": len(active),
        "active_ticket": active[0].ticket_number if active else "",
    }


def assign_available_engineer(db: Session, request: Request) -> User | None:
    """Randomly lock and assign one free, active engineer from the call's team."""
    role = TEAM_ROLES.get(request.service_team)
    if not role:
        return None

    busy_usernames = (
        select(Request.assigned_to_username)
        .where(
            Request.assigned_to_username.is_not(None),
            Request.status.in_(BUSY_STATUSES),
        )
    )
    candidates = (
        db.query(User)
        .filter(
            User.role == role,
            User.is_active.is_(True),
            or_(User.unavailable_on.is_(None), User.unavailable_on != date.today()),
            ~User.username.in_(busy_usernames),
        )
        .order_by(func.random())
    )
    if db.get_bind().dialect.name == "postgresql":
        candidates = candidates.with_for_update(skip_locked=True)
    engineer = candidates.first()
    if not engineer:
        return None

    request.assigned_to_username = engineer.username
    request.assigned_to_name = engineer.name or engineer.username
    request.status = "Assigned"
    record_maintenance_event(
        db,
        request,
        "engineer_assigned",
        engineer,
        f"Automatically assigned to {engineer.name or engineer.username}.",
    )
    return engineer


def dispatch_waiting_calls(db: Session, service_team: str) -> list[tuple[Request, User]]:
    """Fill waiting calls until every currently available engineer is busy."""
    assigned: list[tuple[Request, User]] = []
    waiting = (
        db.query(Request)
        .filter(
            Request.service_team == service_team,
            Request.status == "Open",
            Request.assigned_to_username.is_(None),
        )
        .order_by(Request.call_received_datetime.asc(), Request.id.asc())
        .all()
    )
    for request in waiting:
        engineer = assign_available_engineer(db, request)
        if not engineer:
            break
        db.flush()
        assigned.append((request, engineer))
    return assigned
