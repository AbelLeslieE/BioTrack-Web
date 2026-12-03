import json
from collections import defaultdict
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Query, Session
from sqlalchemy import func

from backend.auth import get_current_user, require_roles
from backend.database import get_db
from backend.models.asset import Asset
from backend.models.inventory import Inventory
from backend.models.request import Request
from backend.models.user import User
from backend.models.ward_boy_task import WardBoyTask
from backend.services.maintenance_timeline import (
    has_maintenance_event,
    record_maintenance_event,
    serialize_maintenance_timeline,
)
from backend.services.engineer_dispatch import (
    BUSY_STATUSES,
    dispatch_waiting_calls,
    engineer_availability,
    team_for_engineer,
)
from backend.services.ward_boy_service import serialize_ward_boy_task
from backend.services.repair_costs import incurred_cost_components, incurred_cost_expression


ENGINEER_ROLES = ("Manager", "BME", "Electrical", "IT")
VALID_STATUSES = {
    "Open",
    "Assigned",
    "In Progress",
    "Awaiting Parts",
    "External Service",
    "Calibration",
    "Awaiting Verification",
    "Completed",
    "Closed",
}

LOCKED_REPAIR_STATUSES = {"Awaiting Verification", "Completed", "Closed"}

router = APIRouter(
    prefix="/api/engineer",
    tags=["Engineering"],
    dependencies=[Depends(require_roles(*ENGINEER_ROLES))],
)


def _service_team_for(current_user: User) -> str | None:
    """Managers can see every call; each engineering role sees its own discipline."""
    if current_user.role == "BME":
        return "Biomedical"
    if current_user.role == "Electrical":
        return "Electrical"
    if current_user.role == "IT":
        return "IT"
    return None


def _calls_for_team(db: Session, current_user: User) -> Query:
    calls = db.query(Request)
    service_team = _service_team_for(current_user)
    if service_team:
        calls = calls.filter(Request.service_team == service_team)
    return calls


def _saved_spare_parts(value: str | None) -> list[dict]:
    """Read structured parts from new tickets while tolerating legacy free text."""
    try:
        parts = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    quantities: dict[int, int] = defaultdict(int)
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict):
            continue
        inventory_id, quantity = part.get("inventory_id"), part.get("quantity")
        if type(inventory_id) is int and inventory_id > 0 and type(quantity) is int and quantity > 0:
            quantities[inventory_id] += quantity
    return [
        {"inventory_id": inventory_id, "quantity": quantity}
        for inventory_id, quantity in sorted(quantities.items())
    ]


def _normalise_spare_parts(parts: list["SparePartUse"]) -> list[dict]:
    quantities: dict[int, int] = defaultdict(int)
    for part in parts:
        quantities[part.inventory_id] += part.quantity
    return [
        {"inventory_id": inventory_id, "quantity": quantity}
        for inventory_id, quantity in sorted(quantities.items())
    ]


def _inventory_items_for_parts(db: Session, service_team: str, *part_lists: list[dict]) -> dict[int, Inventory]:
    item_ids = sorted({part["inventory_id"] for parts in part_lists for part in parts})
    if not item_ids:
        return {}
    items = (
        db.query(Inventory)
        .filter(Inventory.id.in_(item_ids), Inventory.service_team == service_team)
        .order_by(Inventory.id.asc())
        .with_for_update()
        .all()
    )
    items_by_id = {item.id: item for item in items}
    missing = [item_id for item_id in item_ids if item_id not in items_by_id]
    if missing:
        raise HTTPException(status_code=422, detail="One or more selected spare parts are not in this department's inventory.")
    return items_by_id


def _part_quantity_map(parts: list[dict]) -> dict[int, int]:
    return {part["inventory_id"]: part["quantity"] for part in parts}


def _consumed_spare_parts(ticket: Request) -> list[dict]:
    if ticket.consumed_spare_parts is not None:
        return _saved_spare_parts(ticket.consumed_spare_parts)
    # Older releases stored consumed quantities in the same field as selections.
    return _saved_spare_parts(ticket.spare_parts) if ticket.stock_deducted else []


def _additional_spare_parts(selected_parts: list[dict], consumed_parts: list[dict]) -> list[dict]:
    selected = _part_quantity_map(selected_parts)
    consumed = _part_quantity_map(consumed_parts)
    if any(selected.get(item, 0) < quantity for item, quantity in consumed.items()):
        raise HTTPException(
            status_code=409,
            detail="Previously consumed spare parts cannot be removed or reduced.",
        )
    return [
        {"inventory_id": item, "quantity": quantity - consumed.get(item, 0)}
        for item, quantity in sorted(selected.items())
        if quantity > consumed.get(item, 0)
    ]


def _sync_spare_part_reservations(
    db: Session,
    ticket: Request,
    selected_parts: list[dict],
    saved_parts: list[dict],
) -> dict[int, Inventory]:
    old_parts = saved_parts if ticket.parts_reserved else []
    items_by_id = _inventory_items_for_parts(db, ticket.service_team, selected_parts, old_parts)
    old_quantities = _part_quantity_map(old_parts)
    new_quantities = _part_quantity_map(selected_parts)

    insufficient = []
    for inventory_id, new_quantity in new_quantities.items():
        item = items_by_id[inventory_id]
        available_for_ticket = (
            (item.current_stock or 0)
            - (item.reserved_stock or 0)
            + old_quantities.get(inventory_id, 0)
        )
        if new_quantity > available_for_ticket:
            insufficient.append(item.item_name)

    if insufficient:
        raise HTTPException(
            status_code=422,
            detail=f"Insufficient unreserved stock for: {', '.join(insufficient)}.",
        )

    for inventory_id in set(old_quantities) | set(new_quantities):
        item = items_by_id[inventory_id]
        item.reserved_stock = max(
            0,
            (item.reserved_stock or 0)
            - old_quantities.get(inventory_id, 0)
            + new_quantities.get(inventory_id, 0),
        )
    ticket.parts_reserved = bool(selected_parts)
    return items_by_id


def _consume_reserved_parts(ticket: Request, parts: list[dict], items_by_id: dict[int, Inventory]) -> None:
    for part in parts:
        item = items_by_id[part["inventory_id"]]
        quantity = part["quantity"]
        if (item.current_stock or 0) < quantity:
            raise HTTPException(status_code=422, detail=f"Insufficient stock for: {item.item_name}.")
        item.current_stock = (item.current_stock or 0) - quantity
        item.reserved_stock = max(0, (item.reserved_stock or 0) - quantity)
    ticket.parts_reserved = False
    ticket.stock_deducted = True


def _parts_cost(parts: list[dict], items_by_id: dict[int, Inventory]) -> float:
    return round(sum(
        (items_by_id[part["inventory_id"]].purchase_price or 0) * part["quantity"]
        for part in parts
    ), 2)


def _repair_cost_summary(db: Session, ticket: Request) -> dict:
    identifier = ticket.equipment_identifier
    asset = None
    if identifier:
        asset = (
            db.query(Asset)
            .filter(
                (
                    (Asset.asset_code == identifier)
                    | (Asset.equipment_no == identifier)
                    | (Asset.serial_number == identifier)
                ),
                Asset.service_team == ticket.service_team,
            )
            .first()
        )
    identifiers = (
        {value for value in (asset.asset_code, asset.equipment_no, asset.serial_number) if value}
        if asset else {identifier} if identifier else set()
    )
    cumulative = (
        db.query(func.coalesce(func.sum(incurred_cost_expression()), 0))
        .filter(Request.equipment_identifier.in_(identifiers), Request.service_team == ticket.service_team)
        .scalar()
        if identifiers else sum(incurred_cost_components(ticket))
    )
    purchase_value = float(asset.purchase_value or 0) if asset else 0
    threshold = round(purchase_value * 0.40, 2)
    cumulative = round(float(cumulative), 2)
    return {
        "asset_purchase_value": purchase_value,
        "cumulative_repair_cost": cumulative,
        "replacement_threshold": threshold,
        "replacement_recommended": bool(purchase_value > 0 and cumulative > threshold),
    }


@router.get("/dashboard")
def engineer_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    team_calls = _calls_for_team(db, current_user)
    calls_query = team_calls
    if current_user.role != "Manager":
        calls_query = calls_query.filter(Request.assigned_to_username == current_user.username)
    calls = calls_query.order_by(Request.call_received_datetime.desc()).all()
    active_statuses = set(BUSY_STATUSES) | {"Open"}
    completed_today = sum(
        1
        for call in calls
        if call.status in {"Completed", "Closed"}
        and call.fixed_datetime
        and call.fixed_datetime.date() == date.today()
    )
    service_team = _service_team_for(current_user)

    return {
        "service_team": service_team or "All",
        "availability": engineer_availability(db, current_user) if current_user.role != "Manager" else None,
        "assigned_calls": sum(call.status in active_statuses for call in calls),
        "in_progress": sum(call.status == "In Progress" for call in calls),
        "critical_calls": sum(call.priority == "Critical" and call.status in active_statuses for call in calls),
        "completed_today": completed_today,
        "online_equipment": db.query(Asset).filter(Asset.status == "Active").count(),
        "offline_equipment": db.query(Asset).filter(Asset.status == "Out of Service").count(),
        "pm_due_today": sum(
            call.problem_category == "Preventive Maintenance" and call.status in active_statuses
            for call in calls
        ),
        "assigned": [
            {
                "id": call.id,
                "ticket": call.ticket_number,
                "equipment": call.equipment_name,
                "equipment_id": call.equipment_identifier,
                "department": call.department,
                "location": call.location,
                "reported_by": call.reported_by,
                "issue": call.problem_category,
                "description": call.failure_description,
                "priority": call.priority,
                "status": call.status,
                "assigned_to_username": call.assigned_to_username or "",
                "assigned_to_name": call.assigned_to_name or "",
                "reported_time": call.call_received_datetime.strftime("%d %b %Y %I:%M %p")
                if call.call_received_datetime
                else "",
            }
            for call in calls
            if call.status in active_statuses
        ][:10],
        "activity": [
            {
                "title": f"{call.ticket_number} · {call.status}",
                "time": call.call_received_datetime.strftime("%d %b %Y %I:%M %p")
                if call.call_received_datetime
                else "",
            }
            for call in calls[:5]
        ],
    }


@router.get("/ticket/{ticket_id}")
def get_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = (
        _calls_for_team(db, current_user)
        .filter(Request.id == ticket_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Maintenance call not found.")

    ward_boy_tasks = (
        db.query(WardBoyTask)
        .filter(WardBoyTask.request_id == ticket.id)
        .order_by(WardBoyTask.requested_at.asc())
        .all()
    )

    saved_parts = _saved_spare_parts(ticket.spare_parts)
    consumed_parts = _consumed_spare_parts(ticket)
    incurred_parts_cost, incurred_service_cost = incurred_cost_components(ticket)
    return {
        "id": ticket.id,
        "ticket": ticket.ticket_number,
        "service_team": ticket.service_team,
        "equipment": ticket.equipment_name,
        "equipment_id": ticket.equipment_identifier,
        "department": ticket.department,
        "location": ticket.location,
        "reported_by": ticket.reported_by,
        "priority": ticket.priority,
        "status": ticket.status,
        "assigned_to_username": ticket.assigned_to_username or "",
        "assigned_to_name": ticket.assigned_to_name or "",
        "issue": ticket.problem_category,
        "description": ticket.failure_description,
        "received": ticket.call_received_datetime.strftime("%d %b %Y %I:%M %p")
        if ticket.call_received_datetime
        else "",
        "notes": ticket.engineer_notes or "",
        "work_done": ticket.work_done or "",
        "downtime": ticket.final_downtime_hours or 0,
        "spare_parts": saved_parts,
        "consumed_spare_parts": consumed_parts,
        "pending_spare_parts": _additional_spare_parts(saved_parts, consumed_parts),
        "incurred_parts_cost": incurred_parts_cost,
        "incurred_service_cost": incurred_service_cost,
        "stock_deducted": ticket.stock_deducted,
        "parts_reserved": ticket.parts_reserved,
        "parts_cost": ticket.parts_cost or 0,
        "service_cost": ticket.service_cost or 0,
        "total_repair_cost": round((ticket.parts_cost or 0) + (ticket.service_cost or 0), 2),
        "verification_status": ticket.verification_status or "Not Required",
        "timeline": serialize_maintenance_timeline(ticket),
        **_repair_cost_summary(db, ticket),
        "ward_boy_tasks": [serialize_ward_boy_task(task, ticket) for task in ward_boy_tasks],
    }


@router.post("/ticket/{ticket_id}/viewed")
def mark_ticket_viewed(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = _calls_for_team(db, current_user).filter(Request.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Maintenance call not found.")
    if not has_maintenance_event(ticket, "ticket_viewed"):
        record_maintenance_event(db, ticket, "ticket_viewed", current_user)
        db.commit()
    return {"success": True}


@router.get("/maintenance")
def get_maintenance(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    calls = _calls_for_team(db, current_user).order_by(Request.call_received_datetime.desc()).all()
    return {
        "total_calls": len(calls),
        "inprogress": sum(call.status == "In Progress" for call in calls),
        "completed": sum(call.status in {"Completed", "Closed"} for call in calls),
        "downtime": round(sum(call.final_downtime_hours or 0 for call in calls), 2),
        "calls": [
            {
                "id": call.id,
                "ticket": call.ticket_number,
                "service_team": call.service_team,
                "equipment": call.equipment_name,
                "department": call.department,
                "location": call.location,
                "received": call.call_received_datetime.strftime("%d %b %Y %I:%M %p")
                if call.call_received_datetime
                else "",
                "status": call.status,
                "assigned_to_username": call.assigned_to_username or "",
                "assigned_to_name": call.assigned_to_name or "",
                "priority": call.priority,
                "downtime": call.final_downtime_hours or 0,
                "issue": call.problem_category,
                "description": call.failure_description,
            }
            for call in calls
        ],
    }


class SparePartUse(BaseModel):
    inventory_id: int
    quantity: int = Field(gt=0)


class TicketUpdate(BaseModel):
    status: str
    engineer_notes: str = ""
    work_done: str = ""
    spare_parts: list[SparePartUse] = Field(default_factory=list)
    start_work: bool = False
    complete_work: bool = False
    service_cost: float | None = Field(default=None, ge=0, le=100_000_000)


class AssignmentUpdate(BaseModel):
    username: str | None = None


class AvailabilityUpdate(BaseModel):
    absent_today: bool
    note: str = Field(default="", max_length=300)


@router.get("/availability")
def get_engineer_availability(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in {"BME", "Electrical", "IT"}:
        raise HTTPException(status_code=403, detail="Availability is only available to engineers.")
    return engineer_availability(db, current_user)


@router.post("/dispatch-waiting")
def refresh_automatic_dispatch(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    service_team = team_for_engineer(current_user)
    if not service_team:
        raise HTTPException(status_code=403, detail="Automatic dispatch is only available to engineers.")
    assigned = dispatch_waiting_calls(db, service_team)
    db.commit()
    return {
        "success": True,
        "assigned": [
            {
                "ticket": request.ticket_number,
                "engineer": engineer.name or engineer.username,
            }
            for request, engineer in assigned
        ],
    }


@router.put("/availability")
def update_engineer_availability(
    payload: AvailabilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in {"BME", "Electrical", "IT"}:
        raise HTTPException(status_code=403, detail="Only engineers can change their own availability.")

    released = []
    if payload.absent_today:
        current_user.unavailable_on = date.today()
        current_user.availability_note = payload.note.strip() or "Absent today"
        pending = (
            db.query(Request)
            .filter(
                Request.assigned_to_username == current_user.username,
                Request.status == "Assigned",
            )
            .with_for_update()
            .all()
        )
        for ticket in pending:
            record_maintenance_event(
                db,
                ticket,
                "engineer_reassigned",
                current_user,
                f"{current_user.name or current_user.username} marked absent; call returned to dispatch.",
            )
            ticket.assigned_to_username = None
            ticket.assigned_to_name = None
            ticket.status = "Open"
            released.append(ticket.ticket_number)
    else:
        current_user.unavailable_on = None
        current_user.availability_note = None

    db.flush()
    service_team = team_for_engineer(current_user)
    reassigned = dispatch_waiting_calls(db, service_team) if service_team else []
    db.commit()
    return {
        **engineer_availability(db, current_user),
        "released_calls": released,
        "automatically_assigned": [ticket.ticket_number for ticket, _ in reassigned],
    }


@router.get("/technicians")
def list_technicians(
    service_team: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    enforced_team = _service_team_for(current_user)
    selected_team = enforced_team or service_team
    role_for_team = {"Biomedical": "BME", "Electrical": "Electrical", "IT": "IT"}.get(selected_team)
    query = db.query(User).filter(
        User.role.in_(("BME", "Electrical", "IT")),
        User.is_active.is_(True),
    )
    if role_for_team:
        query = query.filter(User.role == role_for_team)
    return [
        {
            "username": user.username,
            "name": user.name or user.username,
            "service_team": _service_team_for(user),
            **engineer_availability(db, user),
        }
        for user in query.order_by(User.name.asc()).all()
    ]


@router.patch("/ticket/{ticket_id}/assignment")
def assign_ticket(
    ticket_id: int,
    payload: AssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = (
        _calls_for_team(db, current_user)
        .filter(Request.id == ticket_id)
        .with_for_update()
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Maintenance call not found.")

    if payload.username:
        technician = db.query(User).filter(User.username == payload.username).first()
        if not technician or _service_team_for(technician) != ticket.service_team:
            raise HTTPException(status_code=422, detail="Select a technician from this engineering department.")
        availability = engineer_availability(db, technician, exclude_request_id=ticket.id)
        if not availability["available"]:
            raise HTTPException(
                status_code=409,
                detail=f"{technician.name or technician.username} is currently {availability['status'].lower()}.",
            )
        ticket.assigned_to_username = technician.username
        ticket.assigned_to_name = technician.name or technician.username
        record_maintenance_event(
            db,
            ticket,
            "engineer_assigned",
            current_user,
            f"Assigned to {technician.name or technician.username}.",
        )
        if ticket.status == "Open":
            ticket.status = "Assigned"
    else:
        previous_name = ticket.assigned_to_name or ticket.assigned_to_username
        ticket.assigned_to_username = None
        ticket.assigned_to_name = None
        if ticket.status == "Assigned":
            ticket.status = "Open"
        if previous_name:
            record_maintenance_event(
                db,
                ticket,
                "engineer_reassigned",
                current_user,
                f"{previous_name} was removed from this call.",
            )
    db.commit()
    return {
        "success": True,
        "status": ticket.status,
        "assigned_to_username": ticket.assigned_to_username or "",
        "assigned_to_name": ticket.assigned_to_name or "",
    }


@router.put("/ticket/{ticket_id}")
def update_ticket(
    ticket_id: int,
    payload: TicketUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = (
        _calls_for_team(db, current_user)
        .filter(Request.id == ticket_id)
        .with_for_update()
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Maintenance call not found.")
    if payload.status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid maintenance status.")
    if ticket.status in LOCKED_REPAIR_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="This repair is locked unless the department reopens it.",
        )
    if payload.start_work and payload.complete_work:
        raise HTTPException(status_code=422, detail="Start and complete the repair separately.")
    if not payload.complete_work and payload.status in LOCKED_REPAIR_STATUSES:
        raise HTTPException(
            status_code=422,
            detail="Use Complete Repair, then let the department verify and close the call.",
        )

    selected_parts = _normalise_spare_parts(payload.spare_parts)
    saved_parts = _saved_spare_parts(ticket.spare_parts)
    consumed_parts = _consumed_spare_parts(ticket)
    selected_additions = _additional_spare_parts(selected_parts, consumed_parts)
    saved_additions = _additional_spare_parts(saved_parts, consumed_parts)
    incurred_parts, incurred_service = incurred_cost_components(ticket)
    service_cost = round(payload.service_cost if payload.service_cost is not None else (ticket.service_cost or 0), 2)
    if service_cost < incurred_service:
        raise HTTPException(
            status_code=409,
            detail="Total service cost cannot be less than the cost from completed repair attempts.",
        )

    items_by_id = _sync_spare_part_reservations(db, ticket, selected_additions, saved_additions)
    ticket.parts_cost = round(incurred_parts + _parts_cost(selected_additions, items_by_id), 2)
    ticket.consumed_spare_parts = json.dumps(consumed_parts)
    ticket.incurred_parts_cost = incurred_parts
    ticket.incurred_service_cost = incurred_service
    next_status = "In Progress" if payload.start_work else "Awaiting Verification" if payload.complete_work else payload.status
    if payload.complete_work:
        _consume_reserved_parts(ticket, selected_additions, items_by_id)
        ticket.consumed_spare_parts = json.dumps(selected_parts)
        ticket.incurred_parts_cost = ticket.parts_cost
        ticket.incurred_service_cost = service_cost

    ticket.engineer_notes = payload.engineer_notes
    ticket.work_done = payload.work_done
    ticket.service_cost = service_cost
    ticket.spare_parts = json.dumps(selected_parts)
    ticket.status = next_status

    if payload.start_work and not ticket.assigned_to_username and current_user.role != "Manager":
        ticket.assigned_to_username = current_user.username
        ticket.assigned_to_name = current_user.name or current_user.username

    if ticket.status == "In Progress" and ticket.engineer_start_datetime is None:
        ticket.engineer_start_datetime = datetime.now()
        record_maintenance_event(
            db,
            ticket,
            "engineer_arrived",
            current_user,
            "Engineer started work at the department.",
            ticket.engineer_start_datetime,
        )
    if ticket.status in {"Awaiting Verification", "Completed", "Closed"} and ticket.fixed_datetime is None:
        ticket.fixed_datetime = datetime.now()
        ticket.verification_status = "Pending"
        ticket.verified_at = None
        record_maintenance_event(
            db,
            ticket,
            "repair_completed",
            current_user,
            ticket.work_done,
            ticket.fixed_datetime,
        )
        if ticket.call_received_datetime:
            ticket.calculated_downtime_hours = round(
                (ticket.fixed_datetime - ticket.call_received_datetime).total_seconds() / 3600,
                2,
            )
            if ticket.manual_downtime_hours is None:
                ticket.final_downtime_hours = ticket.calculated_downtime_hours

    newly_assigned = []
    if payload.complete_work:
        db.flush()
        newly_assigned = dispatch_waiting_calls(db, ticket.service_team)
    db.commit()
    db.refresh(ticket)
    return {
        "success": True,
        "message": "Ticket updated successfully.",
        "status": ticket.status,
        **_repair_cost_summary(db, ticket),
        "automatically_assigned": [request.ticket_number for request, _ in newly_assigned],
    }
