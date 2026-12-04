# ==========================================
# IMPORTS
# ==========================================
from backend.schemas.pm_schema import (
    PMScheduleCreate,
    PMScheduleUpdate,
    PMComplete,
    PMResponse,
    PMDepartmentResponse,
    PMReschedule,
)
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db

from backend.models.pm_schedule import PMSchedule
from backend.models.asset import Asset
from backend.models.user import User
from backend.services.service_team import scope_to_team

from backend.services.pm_service import (
    complete_pm,
    update_all_pm_status
)
from backend.services.operational_audit import record_operational_audit
from backend.auth import get_current_user, require_roles

# ==========================================
# ROUTER
# ==========================================

router = APIRouter(
    prefix="/api/pm",
    tags=["Preventive Maintenance"],
    dependencies=[Depends(require_roles("Manager", "BME", "Electrical", "IT"))],
)

department_user_router = APIRouter(
    prefix="/api/user/pm-schedule",
    tags=["Department PM Schedule"],
)


def serialize_pm_schedule(schedule: PMSchedule) -> dict:
    asset = schedule.asset
    return {
        "id": schedule.id,
        "asset_id": schedule.asset_id,
        "asset_code": asset.asset_code if asset else "",
        "equipment_name": asset.equipment_name if asset else "Unknown equipment",
        "department": asset.department if asset else schedule.department,
        "location": asset.location if asset else schedule.location,
        "scheduled_date": schedule.scheduled_date,
        "completed_date": schedule.completed_date,
        "frequency_days": schedule.frequency_days,
        "status": schedule.status,
        "remarks": schedule.remarks or "",
        "department_response": schedule.department_response or "Pending",
        "department_response_note": schedule.department_response_note or "",
        "department_response_at": schedule.department_response_at,
        "service_team": asset.service_team if asset else "Biomedical",
        "engineer_id": schedule.engineer_id,
        "original_scheduled_date": schedule.original_scheduled_date,
        "rescheduled_at": schedule.rescheduled_at,
        "rescheduled_by": schedule.rescheduled_by or "",
        "reschedule_reason": schedule.reschedule_reason or "",
    }


@department_user_router.get("", dependencies=[Depends(require_roles("User"))])
def get_department_pm_schedule(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Expose PM schedules only for assets assigned to the user's department."""
    if not current_user.department:
        return []

    update_all_pm_status(db)
    schedules = (
        db.query(PMSchedule)
        .join(Asset, PMSchedule.asset_id == Asset.id)
        .filter(Asset.department == current_user.department)
        .order_by(PMSchedule.scheduled_date.asc())
        .all()
    )
    return [serialize_pm_schedule(schedule) for schedule in schedules]


@department_user_router.post("/{schedule_id}/response", dependencies=[Depends(require_roles("User"))])
def respond_to_department_pm_schedule(
    schedule_id: int,
    payload: PMDepartmentResponse,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response = payload.response.strip().title()
    if response not in {"Approved", "Denied"}:
        raise HTTPException(status_code=422, detail="Choose Approved or Denied.")
    if response == "Denied" and not (payload.note or "").strip():
        raise HTTPException(status_code=422, detail="Add a short reason so the engineering team can reschedule.")

    schedule = (
        db.query(PMSchedule)
        .join(Asset, PMSchedule.asset_id == Asset.id)
        .filter(PMSchedule.id == schedule_id, Asset.department == current_user.department)
        .with_for_update(of=PMSchedule)
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="PM schedule not found for your department.")
    if schedule.completed_date is not None or schedule.status == "Completed":
        raise HTTPException(status_code=409, detail="Completed PM schedules cannot be changed.")
    if schedule.scheduled_date != payload.scheduled_date:
        raise HTTPException(status_code=409, detail="This PM visit was rescheduled. Refresh before responding.")

    schedule.department_response = response
    schedule.department_response_note = (payload.note or "").strip()
    schedule.department_response_at = datetime.now()
    db.commit()
    db.refresh(schedule)
    return {"success": True, "schedule": serialize_pm_schedule(schedule)}


# ==========================================
# DASHBOARD
# ==========================================

@router.get("/form-data")
def pm_form_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return one consistent data set for the PM scheduling drawer."""
    assets = (
        scope_to_team(db.query(Asset), Asset, current_user)
        .order_by(Asset.equipment_name.asc())
        .all()
    )
    departments = {
        value.strip()
        for value, in db.query(User.department)
        .filter(User.role == "User", User.department.is_not(None))
        .all()
        if value and value.strip()
    }
    departments.update(
        asset.department.strip()
        for asset in assets
        if asset.department and asset.department.strip()
    )
    engineer_query = db.query(User).filter(User.role.in_(("BME", "Electrical", "IT")), User.is_active.is_(True))
    if current_user.role != "Manager":
        engineer_query = engineer_query.filter(User.role == current_user.role)
    engineers = engineer_query.order_by(User.name.asc(), User.username.asc()).all()
    return {
        "departments": sorted(departments),
        "assets": [
            {
                "id": asset.id,
                "equipment_name": asset.equipment_name,
                "asset_code": asset.asset_code,
                "department": asset.department,
                "pm_frequency": asset.pm_frequency,
                "service_team": asset.service_team,
            }
            for asset in assets
        ],
        "engineers": [
            {
                "id": engineer.id,
                "name": engineer.name or engineer.username,
                "service_team": {"BME": "Biomedical", "Electrical": "Electrical", "IT": "IT"}.get(engineer.role),
            }
            for engineer in engineers
        ],
    }

@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    update_all_pm_status(db)
    query = scope_to_team(
        db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
        Asset,
        current_user,
    )
    schedules = query.all()
    return {
        "total": len(schedules),
        "upcoming": sum(item.status == "Upcoming" for item in schedules),
        "due": sum(item.status == "Due" for item in schedules),
        "overdue": sum(item.status == "Overdue" for item in schedules),
        "completed": sum(item.status == "Completed" for item in schedules),
    }


# ==========================================
# ALL PM
# ==========================================

@router.get("/all")
def all_pm(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    update_all_pm_status(db)

    schedules = (
        scope_to_team(
            db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
            Asset,
            current_user,
        )
        .order_by(PMSchedule.scheduled_date.asc())
        .all()
    )
    return [serialize_pm_schedule(schedule) for schedule in schedules]


# ==========================================
# UPCOMING PM
# ==========================================

def _team_schedules_by_status(db: Session, current_user: User, status: str) -> list[dict]:
    update_all_pm_status(db)
    schedules = (
        scope_to_team(
            db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
            Asset,
            current_user,
        )
        .filter(PMSchedule.status == status)
        .order_by(PMSchedule.scheduled_date.asc())
        .all()
    )
    return [serialize_pm_schedule(schedule) for schedule in schedules]


@router.get("/upcoming")
def upcoming_pm(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _team_schedules_by_status(db, current_user, "Upcoming")


# ==========================================
# DUE PM
# ==========================================

@router.get("/due")
def due_pm(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _team_schedules_by_status(db, current_user, "Due")


# ==========================================
# OVERDUE PM
# ==========================================

@router.get("/overdue")
def overdue_pm(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _team_schedules_by_status(db, current_user, "Overdue")


# ==========================================
# SINGLE PM
# ==========================================

@router.get("/{schedule_id}")
def get_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    schedule = (
        scope_to_team(
            db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
            Asset,
            current_user,
        )
        .filter(PMSchedule.id == schedule_id)
        .first()
    )

    if schedule is None:

        raise HTTPException(
            status_code=404,
            detail="PM Schedule not found"
        )

    return serialize_pm_schedule(schedule)


# ==========================================
# CREATE PM
# ==========================================

@router.post("/create")
def create_schedule(
    request: PMScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    department = request.department.strip()
    if request.scheduled_date < date.today():
        raise HTTPException(status_code=422, detail="PM visits cannot be scheduled in the past.")
    asset = (
        scope_to_team(db.query(Asset), Asset, current_user)
        .filter(Asset.id == request.asset_id)
        .with_for_update(of=Asset)
        .first()
    )
    if not asset:
        raise HTTPException(status_code=404, detail="Selected engineering asset was not found.")
    if asset.department and asset.department.strip() != department:
        raise HTTPException(
            status_code=422,
            detail="This asset is assigned to a different department.",
        )
    engineer = db.get(User, request.engineer_id) if request.engineer_id else None
    expected_role = {"Biomedical": "BME", "Electrical": "Electrical", "IT": "IT"}.get(asset.service_team)
    if not engineer or not engineer.is_active or engineer.role != expected_role:
        raise HTTPException(status_code=422, detail=f"Select an engineer from the {asset.service_team} team.")
    duplicate = (
        db.query(PMSchedule)
        .filter(
            PMSchedule.asset_id == asset.id,
            PMSchedule.scheduled_date == request.scheduled_date,
            PMSchedule.status != "Completed",
        )
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="This asset already has a PM visit on that date.")

    # Scheduling an unassigned asset also assigns it to the selected department.
    if not asset.department:
        asset.department = department

    # The asset owns the recurring interval used to calculate its next PM visit
    # after the current visit is completed.
    asset.pm_frequency = request.frequency_days

    schedule = PMSchedule(

        asset_id=request.asset_id,

        frequency_days=request.frequency_days,

        scheduled_date=request.scheduled_date,

        engineer_id=request.engineer_id,

        remarks=request.remarks,

        department=department,

        location=asset.location

    )

    db.add(schedule)

    db.commit()

    db.refresh(schedule)

    return schedule


@router.patch("/{schedule_id}/reschedule")
def reschedule_pm_visit(
    schedule_id: int,
    payload: PMReschedule,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    schedule = (
        scope_to_team(
            db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
            Asset,
            current_user,
        )
        .filter(PMSchedule.id == schedule_id)
        .with_for_update(of=PMSchedule)
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="PM schedule not found.")
    if schedule.status == "Completed":
        raise HTTPException(status_code=409, detail="Completed PM visits cannot be rescheduled.")
    if schedule.scheduled_date == payload.scheduled_date:
        raise HTTPException(status_code=422, detail="Choose a different PM date.")
    if payload.scheduled_date < date.today():
        raise HTTPException(status_code=422, detail="The new PM date cannot be in the past.")
    duplicate = (
        db.query(PMSchedule)
        .filter(
            PMSchedule.id != schedule.id,
            PMSchedule.asset_id == schedule.asset_id,
            PMSchedule.scheduled_date == payload.scheduled_date,
            PMSchedule.status != "Completed",
        )
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="This asset already has a PM visit on that date.")

    if schedule.original_scheduled_date is None:
        schedule.original_scheduled_date = schedule.scheduled_date
    previous_date = schedule.scheduled_date
    previous_response = schedule.department_response
    schedule.scheduled_date = payload.scheduled_date
    schedule.rescheduled_at = datetime.now()
    schedule.rescheduled_by = current_user.name or current_user.username
    schedule.reschedule_reason = payload.reason.strip()
    schedule.department_response = "Pending"
    schedule.department_response_note = None
    schedule.department_response_at = None
    schedule.status = "Due" if payload.scheduled_date == date.today() else "Upcoming"
    record_operational_audit(
        db,
        "pm_schedule",
        schedule.id,
        "pm_rescheduled",
        payload.reason,
        current_user,
        {"scheduled_date": previous_date, "department_response": previous_response},
        {"scheduled_date": payload.scheduled_date, "department_response": "Pending"},
    )
    db.commit()
    db.refresh(schedule)
    return {"success": True, "schedule": serialize_pm_schedule(schedule)}

# ==========================================
# COMPLETE PM
# ==========================================

@router.post("/{schedule_id}/complete")
def complete_schedule(
    schedule_id: int,
    request: PMComplete,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Lock the asset first, like QR completion and manual schedule creation.
    # This serializes changes to the asset's recurring schedule.
    allowed = (
        scope_to_team(
            db.query(Asset).join(PMSchedule, Asset.id == PMSchedule.asset_id),
            Asset,
            current_user,
        )
        .filter(PMSchedule.id == schedule_id)
        .with_for_update(of=Asset)
        .first()
    )
    if not allowed:
        raise HTTPException(status_code=404, detail="PM Schedule not found")

    next_schedule = complete_pm(
        db,
        schedule_id,
        current_user.name or current_user.username,
        expected_scheduled_date=request.scheduled_date,
        remarks=request.remarks,
        engineer_id=current_user.id,
    )
    return {
        "message": "PM completed successfully.",
        "next_pm_date": next_schedule.scheduled_date,
        "next_schedule_id": next_schedule.id,
    }


# ==========================================
# DELETE PM
# ==========================================

@router.delete("/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    schedule = (
        scope_to_team(
            db.query(PMSchedule).join(Asset, PMSchedule.asset_id == Asset.id),
            Asset,
            current_user,
        )
        .filter(PMSchedule.id == schedule_id)
        .first()
    )

    if schedule is None:

        raise HTTPException(

            status_code=404,

            detail="PM Schedule not found"

        )

    if schedule.completed_date is not None or schedule.status == "Completed" or schedule.history:
        raise HTTPException(status_code=409, detail="A visit with PM history cannot be deleted.")

    db.delete(schedule)

    db.commit()

    return {

        "message": "PM Schedule Deleted"

    }
