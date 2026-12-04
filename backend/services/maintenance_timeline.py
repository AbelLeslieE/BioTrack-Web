"""Maintenance timeline recording and backwards-compatible serialization."""

from datetime import datetime

from sqlalchemy.orm import Session

from backend.models.maintenance_event import MaintenanceEvent
from backend.models.request import Request


EVENT_LABELS = {
    "call_created": "Call Created",
    "call_received": "Call Received",
    "engineer_assigned": "Engineer Assigned",
    "engineer_reassigned": "Engineer Reassigned",
    "call_accepted": "Call Accepted",
    "critical_escalated": "Critical Call Escalated",
    "critical_unassigned": "Engineering Head Alerted",
    "hod_escalated": "Forwarded to Engineering HOD",
    "hod_acknowledged": "HOD Acknowledged Escalation",
    "admin_escalated": "Forwarded to Administrator",
    "handover_completed": "Work Handed Over",
    "call_delayed": "Work Delayed",
    "cost_adjusted": "Repair Cost Adjusted",
    "downtime_overridden": "Downtime Overridden",
    "ticket_viewed": "Ticket Viewed",
    "engineer_arrived": "Engineer Arrived",
    "repair_completed": "Repair Completed",
    "repair_verified": "Repair Verified",
    "repair_reopened": "Repair Reopened",
}


def record_maintenance_event(
    db: Session,
    request: Request,
    event_type: str,
    actor=None,
    note: str | None = None,
    occurred_at: datetime | None = None,
) -> MaintenanceEvent:
    event = MaintenanceEvent(
        request_id=request.id,
        event_type=event_type,
        occurred_at=occurred_at or datetime.now(),
        actor_username=getattr(actor, "username", None),
        actor_name=(getattr(actor, "name", None) or getattr(actor, "username", None)),
        actor_role=getattr(actor, "role", None),
        note=(note or "").strip() or None,
    )
    db.add(event)
    return event


def has_maintenance_event(request: Request, event_type: str) -> bool:
    return any(event.event_type == event_type for event in request.timeline_events)


def serialize_maintenance_timeline(request: Request) -> list[dict]:
    """Return stored events, with legacy field fallbacks for older tickets."""
    events = sorted(
        request.timeline_events,
        key=lambda event: (event.occurred_at, event.id or 0),
    )
    if not events:
        legacy = [
            ("call_created", request.call_received_datetime),
            ("call_received", request.call_received_datetime),
            ("engineer_arrived", request.engineer_start_datetime),
            ("repair_completed", request.fixed_datetime),
        ]
        return [
            {
                "type": event_type,
                "label": EVENT_LABELS[event_type],
                "occurred_at": occurred_at,
                "actor": "",
                "note": "",
            }
            for event_type, occurred_at in legacy
            if occurred_at
        ]
    return [
        {
            "type": event.event_type,
            "label": EVENT_LABELS.get(event.event_type, event.event_type.replace("_", " ").title()),
            "occurred_at": event.occurred_at,
            "actor": event.actor_name or event.actor_username or "",
            "note": event.note or "",
        }
        for event in events
    ]
