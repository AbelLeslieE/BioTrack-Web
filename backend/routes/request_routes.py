# ==========================================
# IMPORTS
# ==========================================

from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from fastapi import Depends

from backend.database import get_db
from backend.models.request import Request
from backend.models.inventory import Inventory
from backend.models.request_attachment import RequestAttachment
from backend.models.user import User
from backend.models.asset import Asset
from backend.services.maintenance_timeline import record_maintenance_event, serialize_maintenance_timeline
from backend.services.engineer_dispatch import dispatch_waiting_calls
from backend.services.ward_boy_service import create_ward_boy_task
from backend.services.attachment_service import ATTACHMENT_DIRECTORY
from backend.services.operational_audit import record_operational_audit
from backend.auth import get_current_user, require_roles
import json


# ==========================================
# ROUTER
# ==========================================

router = APIRouter(dependencies=[Depends(get_current_user)])

SERVICE_TEAMS = {"Biomedical", "Electrical", "IT"}


class MaintenanceRequestCreate(BaseModel):
    """Validated input accepted from the maintenance-request form."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    department: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=200)
    equipment_identifier: str = Field(min_length=1, max_length=120)
    equipment_name: str = Field(min_length=1, max_length=200)
    make_model: str = Field(default="", max_length=200)
    priority: Literal["Critical", "High", "Medium", "Low"]
    problem_category: Literal[
        "Breakdown",
        "Calibration",
        "Preventive Maintenance",
        "Installation",
        "Accessories",
    ]
    service_team: Literal["Biomedical", "Electrical", "IT"] = "Biomedical"
    failure_description: str = Field(default="", max_length=4000)
    request_ward_boy_pickup: bool = False


class DowntimeOverride(BaseModel):
    """Administrator-supplied downtime stored directly on a maintenance call."""

    model_config = ConfigDict(extra="forbid")

    hours: float = Field(ge=0, le=1_000_000)
    reason: str = Field(min_length=3, max_length=500)


class RepairVerification(BaseModel):
    resolved: bool
    note: str = Field(default="", max_length=2000)
    response_time_score: int | None = Field(default=None, ge=1, le=5)
    repair_quality_score: int | None = Field(default=None, ge=1, le=5)
    communication_score: int | None = Field(default=None, ge=1, le=5)
    satisfaction_comment: str = Field(default="", max_length=2000)


def ticket_number_for(request_id: int, created_at: datetime) -> str:
    """Build a stable ticket number from the database-generated primary key."""
    return f"BT-{created_at.year}-{request_id:06d}"


def _user_request_details(request: Request) -> dict:
    """Return the request detail format used by the department-user portal."""
    spare_parts = request.spare_parts or ""
    try:
        parsed_parts = json.loads(spare_parts)
        if isinstance(parsed_parts, list):
            spare_parts = ", ".join(
                f"Part #{part.get('inventory_id')} × {part.get('quantity', 1)}"
                for part in parsed_parts
                if isinstance(part, dict)
            )
    except (TypeError, json.JSONDecodeError):
        pass

    return {
        "ticket": request.ticket_number,
        "equipment": request.equipment_name,
        "equipment_id": request.equipment_identifier,
        "department": request.department,
        "location": request.location,
        "reported_by": request.reported_by,
        "priority": request.priority,
        "status": request.status,
        "received": request.call_received_datetime,
        "started": request.engineer_start_datetime,
        "completed": request.fixed_datetime,
        "description": request.failure_description,
        "notes": request.engineer_notes,
        "work_done": request.work_done,
        "spare_parts": spare_parts,
        "downtime": request.final_downtime_hours,
        "assigned_to_name": request.assigned_to_name or "Not assigned",
        "service_team": request.service_team,
        "verification_status": request.verification_status or "Not Required",
        "verification_note": request.verification_note or "",
        "timeline": serialize_maintenance_timeline(request),
        "parts_cost": request.parts_cost or 0,
        "service_cost": request.service_cost or 0,
        "total_repair_cost": round((request.parts_cost or 0) + (request.service_cost or 0), 2),
        "satisfaction": {
            "response_time": request.satisfaction_response_time,
            "repair_quality": request.satisfaction_repair_quality,
            "communication": request.satisfaction_communication,
            "comment": request.satisfaction_comment or "",
            "submitted_at": request.satisfaction_submitted_at,
        } if request.satisfaction_submitted_at else None,
    }


# ==========================================
# CREATE REQUEST
# ==========================================

@router.post("/api/requests")
def create_request(
    data: MaintenanceRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Manager", "BME", "Electrical", "IT", "User")),
):

    department = data.department
    if current_user.role == "User":
        if not current_user.department:
            raise HTTPException(status_code=422, detail="Your account has no assigned department.")
        department = current_user.department

    # Registered equipment owns its engineering discipline. This prevents a
    # department user from accidentally routing an Electrical or IT asset to
    # the Biomedical team. Unregistered equipment keeps the selected team.
    registered_asset = (
        db.query(Asset)
        .filter(
            (Asset.asset_code == data.equipment_identifier)
            | (Asset.equipment_no == data.equipment_identifier)
            | (Asset.serial_number == data.equipment_identifier)
        )
        .first()
    )
    service_team = registered_asset.service_team if registered_asset else data.service_team

    created_at = datetime.now()

    request = Request(

        # Assigned after flush from the database-generated primary key.
        ticket_number=None,

        department=department,

        location=data.location,

        reported_by=current_user.name or current_user.username,

        # ==========================================
        # REQUEST OWNER
        # ==========================================

        created_by=current_user.username,

        created_by_role=current_user.role,

        service_team=service_team,

        equipment_identifier=data.equipment_identifier,

        equipment_name=data.equipment_name,

        make_model=data.make_model,

        priority=data.priority,

        problem_category=data.problem_category,

        failure_description=data.failure_description,

        status="Open",

        call_received_datetime=created_at
    )
    db.add(request)

    # The primary key is monotonic and database-owned, so ticket numbers remain
    # unique after deletions and across concurrent submissions.
    db.flush()
    request.ticket_number = ticket_number_for(request.id, created_at)
    record_maintenance_event(db, request, "call_created", current_user, occurred_at=created_at)
    record_maintenance_event(
        db,
        request,
        "call_received",
        current_user,
        f"Received by the {service_team} maintenance team.",
        created_at,
    )
    assigned_pairs = dispatch_waiting_calls(db, service_team)
    assigned_engineer = next((engineer for queued, engineer in assigned_pairs if queued.id == request.id), None)
    ward_boy_task = None
    if data.request_ward_boy_pickup:
        ward_boy_task = create_ward_boy_task(
            db,
            request,
            "Pickup",
            current_user.username,
            current_user.name or current_user.username,
            current_user.role,
            "Collect this equipment for the maintenance team.",
        )
    db.commit()

    db.refresh(request)

    return {
        "success": True,
        "ticket_number": request.ticket_number,
        "ward_boy_pickup_requested": ward_boy_task is not None,
        "ward_boy_task_id": ward_boy_task.id if ward_boy_task else None,
        "auto_assigned": assigned_engineer is not None,
        "assigned_to_username": assigned_engineer.username if assigned_engineer else None,
        "assigned_to_name": (assigned_engineer.name or assigned_engineer.username) if assigned_engineer else None,
        "assignment_message": (
            f"Automatically assigned to {assigned_engineer.name or assigned_engineer.username}."
            if assigned_engineer
            else "No free engineer is available right now. The call is waiting for automatic assignment."
        ),
    }
    # ==========================================
# GET ALL REQUESTS
# ==========================================

@router.get("/api/requests", dependencies=[Depends(require_roles("Manager", "BME"))])
def get_requests(
    db: Session = Depends(get_db),
    limit: int = 250,
    offset: int = 0,
):

    page_size = max(1, min(int(limit), 500))
    page_offset = max(0, int(offset))
    requests = (
        db.query(Request)
        .order_by(Request.id.desc())
        .offset(page_offset)
        .limit(page_size)
        .all()
    )

    result = []

    for request in requests:

        result.append({

            "ticket":
                request.ticket_number,

            "department":
                request.department,

            "equipment":
                request.equipment_name,

            "priority":
                request.priority,

            "status":
                request.status,

            "reportedBy":
                request.reported_by,

            "category":
                request.problem_category,

            "description":
                request.failure_description,

            "engineerNotes":
                request.engineer_notes,

            "workDone":
                request.work_done,

            "spareParts":
                request.spare_parts,
            "callReceived":
                str(request.call_received_datetime),

            "engineerStart":
                str(request.engineer_start_datetime),

            "fixedTime":
                str(request.fixed_datetime),

            "downtime":
                request.final_downtime_hours,
        })

    return result
# ==========================================
# KPI COUNTS
# ==========================================

@router.get("/api/kpis", dependencies=[Depends(require_roles("Manager", "BME"))])
def get_kpis(
    db: Session = Depends(get_db)
):

    open_calls = (
        db.query(Request)
        .filter(Request.status == "Open")
        .count()
    )

    in_progress = (
        db.query(Request)
        .filter(
            Request.status == "In Progress"
        )
        .count()
    )

    awaiting_parts = (
        db.query(Request)
        .filter(
            Request.status == "Awaiting Parts"
        )
        .count()
    )

    start_of_today = datetime.combine(date.today(), time.min)
    start_of_tomorrow = start_of_today + timedelta(days=1)
    closed_today = (
        db.query(Request)
        .filter(
            Request.status == "Closed",
            Request.fixed_datetime >= start_of_today,
            Request.fixed_datetime < start_of_tomorrow,
        )
        .count()
    )

    return {

        "open_calls":
            open_calls,

        "in_progress":
            in_progress,

        "awaiting_parts":
            awaiting_parts,

        "closed_today":
            closed_today

    }
# ==========================================
# UPDATE REQUEST STATUS
# ==========================================

@router.put(
    "/api/requests/{ticket}/status",
    dependencies=[Depends(require_roles("Manager", "BME"))],
)
def update_status(
    ticket: str,
    data: dict,
    db: Session = Depends(get_db)
):

    request = (
        db.query(Request)
        .filter(
            Request.ticket_number == ticket
        )
        .first()
    )

    if not request:

        return {
            "success": False
            
        }
    request.status = data.get("status")

    request.engineer_notes = (
        data.get(
            "engineer_notes",
            request.engineer_notes
        )
    )

    request.work_done = (
        data.get(
            "work_done",
            request.work_done
        )
    )

    request.spare_parts = (
        data.get(
            "spare_parts",
            request.spare_parts
        )
    )

    # ==========================================
    # Start Work Timestamp
    # ==========================================

    if (
        data.get("status")
        == "In Progress"
    ):

        if (
            not request.engineer_start_datetime
        ):

            request.engineer_start_datetime = (
                datetime.now()
            )

    # ==========================================
    # Close Call Timestamp
    # ==========================================

    if (
        data.get("status")
        == "Closed"
    ):

        request.fixed_datetime = (
            datetime.now()
        )

        if (
            request.call_received_datetime
        ):

            downtime_hours = (

                request.fixed_datetime
                -
                request.call_received_datetime

            ).total_seconds() / 3600

            request.calculated_downtime_hours = (
                round(
                    downtime_hours,
                    2
                )
            )

            if request.manual_downtime_hours is None:
                request.final_downtime_hours = (
                    request.calculated_downtime_hours
                )
    db.commit()

    return {
        "success": True
    }


# ==========================================
# ADMIN DOWNTIME OVERRIDE
# ==========================================

@router.patch("/api/requests/{ticket}/downtime")
def override_request_downtime(
    ticket: str,
    data: DowntimeOverride,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Manager")),
):
    """Replace the displayed downtime and preserve the reason in audit history."""

    maintenance_request = (
        db.query(Request)
        .filter(Request.ticket_number == ticket)
        .first()
    )
    if not maintenance_request:
        raise HTTPException(status_code=404, detail="Maintenance request not found.")

    hours = round(float(data.hours), 2)
    before = {
        "manual_downtime_hours": maintenance_request.manual_downtime_hours,
        "final_downtime_hours": maintenance_request.final_downtime_hours,
    }
    maintenance_request.manual_downtime_hours = hours
    maintenance_request.final_downtime_hours = hours
    record_operational_audit(
        db,
        "maintenance_request",
        maintenance_request.ticket_number or maintenance_request.id,
        "downtime_override",
        data.reason,
        current_user,
        before,
        {"manual_downtime_hours": hours, "final_downtime_hours": hours},
    )
    record_maintenance_event(db, maintenance_request, "downtime_overridden", current_user, data.reason)
    db.commit()
    db.refresh(maintenance_request)

    return {
        "success": True,
        "ticket": maintenance_request.ticket_number,
        "downtime": maintenance_request.final_downtime_hours,
    }
# ==========================================
# DELETE REQUEST
# ==========================================

@router.delete("/api/requests/{ticket}", dependencies=[Depends(require_roles("Manager"))])
def delete_request(
    ticket: str,
    db: Session = Depends(get_db)
):

    request = (
        db.query(Request)
        .filter(
            Request.ticket_number == ticket
        )
        .first()
    )

    if not request:

        return {
            "success": False,
            "message": "Request not found"
        }

    if request.parts_reserved:
        try:
            reserved_parts = json.loads(request.spare_parts or "[]")
        except (TypeError, json.JSONDecodeError):
            reserved_parts = []
        for part in reserved_parts if isinstance(reserved_parts, list) else []:
            inventory = db.get(Inventory, part.get("inventory_id")) if isinstance(part, dict) else None
            if inventory:
                inventory.reserved_stock = max(0, (inventory.reserved_stock or 0) - int(part.get("quantity", 0) or 0))

    attachments = db.query(RequestAttachment).filter(RequestAttachment.request_id == request.id).all()
    stored_names = [attachment.stored_name for attachment in attachments]

    db.delete(request)

    db.commit()

    for stored_name in stored_names:
        path = ATTACHMENT_DIRECTORY / stored_name
        if path.is_file():
            path.unlink()

    return {
        "success": True
    }
    # ==========================================
# EDIT REQUEST
# ==========================================

@router.put(
    "/api/requests/{ticket}/edit",
    dependencies=[Depends(require_roles("Manager", "BME"))],
)
def edit_request(
    ticket: str,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    request = (
        db.query(Request)
        .filter(
            Request.ticket_number == ticket
        )
        .first()
    )

    if not request:

        return {
            "success": False,
            "message": "Request not found"
        }

    if data.get("call_received"):

        request.call_received_datetime = (
            datetime.fromisoformat(
                data["call_received"]
            )
        )

    if data.get("engineer_start"):

        request.engineer_start_datetime = (
            datetime.fromisoformat(
                data["engineer_start"]
            )
        )

    if data.get("fixed_time"):

        request.fixed_datetime = (
            datetime.fromisoformat(
                data["fixed_time"]
            )
        )

    if "downtime" in data:
        if current_user.role.casefold() != "manager":
            raise HTTPException(status_code=403, detail="Only administrators can change downtime.")
        request.manual_downtime_hours = round(float(data["downtime"]), 2)
        request.final_downtime_hours = request.manual_downtime_hours

    db.commit()

    return {
        "success": True
    }
# ==========================================
# MY REQUESTS
# ==========================================

@router.get("/api/user/request-details/{ticket_number}", dependencies=[Depends(require_roles("User"))])
def get_own_request_details(
    ticket_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = (
        db.query(Request)
        .filter(
            Request.ticket_number == ticket_number,
            Request.department == current_user.department,
        )
        .first()
    )
    if not request:
        raise HTTPException(status_code=404, detail="Maintenance request not found.")
    return _user_request_details(request)


@router.post(
    "/api/user/request-details/{ticket_number}/verification",
    dependencies=[Depends(require_roles("User"))],
)
def verify_completed_repair(
    ticket_number: str,
    payload: RepairVerification,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = (
        db.query(Request)
        .filter(
            Request.ticket_number == ticket_number,
            Request.department == current_user.department,
        )
        .with_for_update()
        .first()
    )
    if not request:
        raise HTTPException(status_code=404, detail="Maintenance request not found.")
    if request.status != "Awaiting Verification":
        raise HTTPException(status_code=409, detail="This repair is not awaiting department verification.")

    if not payload.resolved and len(payload.note.strip()) < 3:
        raise HTTPException(status_code=422, detail="Add a reason before reopening this repair.")
    scores = [payload.response_time_score, payload.repair_quality_score, payload.communication_score]
    if any(score is not None for score in scores) and not all(score is not None for score in scores):
        raise HTTPException(status_code=422, detail="Complete all three satisfaction scores or leave all of them blank.")

    now = datetime.now()
    before = {"status": request.status, "verification_status": request.verification_status}
    request.verification_note = payload.note.strip()
    if payload.resolved:
        request.status = "Closed"
        request.verification_status = "Verified"
        request.verified_at = now
        record_maintenance_event(db, request, "repair_verified", current_user, payload.note, now)
        if all(score is not None for score in scores):
            request.satisfaction_response_time = payload.response_time_score
            request.satisfaction_repair_quality = payload.repair_quality_score
            request.satisfaction_communication = payload.communication_score
            request.satisfaction_comment = payload.satisfaction_comment.strip() or None
            request.satisfaction_submitted_at = now
            request.satisfaction_submitted_by = current_user.username
        message = "The repair was verified and the call is now closed."
    else:
        request.status = "In Progress" if request.assigned_to_username else "Open"
        request.verification_status = "Reopened"
        request.reopened_at = now
        request.reopen_count = (request.reopen_count or 0) + 1
        # Allow a fresh completion timestamp while retaining the prior completion
        # in the immutable event timeline.
        request.fixed_datetime = None
        request.engineer_start_datetime = None
        record_maintenance_event(db, request, "repair_reopened", current_user, payload.note, now)
        message = "The repair was reopened and returned to the maintenance team."

    record_operational_audit(
        db,
        "maintenance_request",
        request.ticket_number or request.id,
        "repair_verified" if payload.resolved else "repair_reopened",
        payload.note.strip() or "Department confirmed the repair is working.",
        current_user,
        before,
        {"status": request.status, "verification_status": request.verification_status},
    )

    db.commit()
    db.refresh(request)
    return {"success": True, "message": message, "request": _user_request_details(request)}

@router.get("/api/user/my-requests")
def get_my_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    requests = (
        db.query(Request)
        .filter(Request.created_by == current_user.username)
        .order_by(Request.id.desc())
        .all()
    )

    total = len(requests)

    open_count = sum(
        1 for r in requests
        if r.status in {"Open", "Assigned"}
    )

    in_progress = sum(
        1 for r in requests
        if r.status == "In Progress"
    )

    completed = sum(
        1 for r in requests
        if r.status in ["Awaiting Verification", "Completed", "Closed"]
    )

    return {

        "success": True,

        "summary": {

            "total": total,
            "open": open_count,
            "in_progress": in_progress,
            "completed": completed

        },

        "requests": [

            {

                "ticket": r.ticket_number,

                "equipment": r.equipment_name,

                "equipment_id": r.equipment_identifier,

                "department": r.department,

                "priority": r.priority,

                "status": r.status,

                "reported_by": r.reported_by,

                "reported_time": str(
                    r.call_received_datetime
                ),

                "downtime": r.final_downtime_hours

            }

            for r in requests

        ]

    }
