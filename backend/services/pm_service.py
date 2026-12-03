# ==========================================
# IMPORTS
# ==========================================

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import case, update
from sqlalchemy.orm import Session

from backend.models.pm_schedule import PMSchedule
from backend.models.pm_history import PMHistory
from backend.models.asset import Asset


# ==========================================
# PM STATUS CALCULATION
# ==========================================

def calculate_pm_status(schedule: PMSchedule):

    """
    Automatically calculate PM status.
    """

    # Already completed
    if schedule.completed_date:
        return "Completed"

    today = date.today()

    if today < schedule.scheduled_date:
        return "Upcoming"

    elif today == schedule.scheduled_date:
        return "Due"

    else:
        return "Overdue"


# ==========================================
# NEXT PM DATE
# ==========================================

def calculate_next_pm_date(asset: Asset, completed_on=None, frequency_days=None):

    """
    Generate the next PM date
    based on frequency.
    """

    frequency = frequency_days or asset.pm_frequency
    if not frequency:
        return None
    return (completed_on or date.today()) + timedelta(days=frequency)


# ==========================================
# UPDATE ALL PM STATUS
# ==========================================

def update_all_pm_status(db: Session):

    """
    Refresh status of every schedule.
    """

    today = date.today()
    current_status = case(
        (PMSchedule.completed_date.is_not(None), "Completed"),
        (PMSchedule.scheduled_date > today, "Upcoming"),
        (PMSchedule.scheduled_date == today, "Due"),
        else_="Overdue",
    )
    db.execute(
        update(PMSchedule)
        .where(PMSchedule.status.is_distinct_from(current_status))
        .values(status=current_status)
        .execution_options(synchronize_session=False)
    )
    db.commit()


# ==========================================
# DASHBOARD COUNTS
# ==========================================

def get_dashboard_statistics(db: Session):

    """
    Returns dashboard KPIs.
    """

    update_all_pm_status(db)

    total = db.query(PMSchedule).count()

    upcoming = db.query(PMSchedule).filter(
        PMSchedule.status == "Upcoming"
    ).count()

    due = db.query(PMSchedule).filter(
        PMSchedule.status == "Due"
    ).count()

    overdue = db.query(PMSchedule).filter(
        PMSchedule.status == "Overdue"
    ).count()

    completed = db.query(PMSchedule).filter(
        PMSchedule.status == "Completed"
    ).count()

    return {

        "total": total,

        "upcoming": upcoming,

        "due": due,

        "overdue": overdue,

        "completed": completed

    }


# ==========================================
# COMPLETE PM
# ==========================================

def complete_pm(
    db: Session,
    schedule_id: int,
    engineer_name: str,
    *,
    expected_scheduled_date: date,
    remarks: str = "",
    engineer_id: int | None = None,
) -> PMSchedule:
    """Close the exact visit and advance its cadence in one transaction."""
    schedule = db.get(PMSchedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="PM schedule not found.")

    asset = db.get(Asset, schedule.asset_id)
    completed_on = date.today()
    frequency = schedule.frequency_days or (asset.pm_frequency if asset else None)
    if asset is None or not frequency or frequency <= 0:
        raise HTTPException(status_code=409, detail="Set a valid PM frequency before completing this visit.")

    old_status = calculate_pm_status(schedule)
    result = db.execute(
        update(PMSchedule)
        .where(
            PMSchedule.id == schedule_id,
            PMSchedule.scheduled_date == expected_scheduled_date,
            PMSchedule.completed_date.is_(None),
            PMSchedule.status != "Completed",
            PMSchedule.department_response != "Denied",
        )
        .values(status="Completed", completed_date=completed_on, checklist_completed=True)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.refresh(schedule)
        if schedule.completed_date is not None or schedule.status == "Completed":
            detail = "This PM visit was already completed. Refresh the schedule."
        elif schedule.scheduled_date != expected_scheduled_date:
            detail = "This PM visit was rescheduled. Refresh before recording completion."
        elif schedule.department_response == "Denied":
            detail = "The department declined this visit. Reschedule it or get a new department response before completing it."
        else:
            detail = "This PM visit changed. Refresh before recording completion."
        raise HTTPException(status_code=409, detail=detail)

    db.add(PMHistory(
        asset_id=schedule.asset_id,
        pm_schedule_id=schedule.id,
        engineer_id=engineer_id,
        engineer_name=engineer_name,
        scheduled_date=expected_scheduled_date,
        completed_date=completed_on,
        remarks=remarks,
        checklist_status="Completed",
        status_before=old_status,
        status_after="Completed",
    ))

    next_pm_date = calculate_next_pm_date(asset, completed_on=completed_on, frequency_days=frequency)
    asset.pm_frequency = frequency
    next_schedule = (
        db.query(PMSchedule)
        .filter(
            PMSchedule.asset_id == asset.id,
            PMSchedule.id != schedule.id,
            PMSchedule.scheduled_date == next_pm_date,
            PMSchedule.completed_date.is_(None),
            PMSchedule.status != "Completed",
        )
        .order_by(PMSchedule.id)
        .first()
    )
    if next_schedule is None:
        next_schedule = PMSchedule(
            asset_id=asset.id,
            department=asset.department or schedule.department,
            location=asset.location or schedule.location,
            engineer_id=schedule.engineer_id,
            scheduled_date=next_pm_date,
            frequency_days=frequency,
            status="Upcoming",
            department_response="Pending",
            remarks=schedule.remarks,
        )
        db.add(next_schedule)

    db.commit()
    return next_schedule


# ==========================================
# GET UPCOMING PM
# ==========================================

def get_upcoming_pm(db: Session):

    update_all_pm_status(db)

    return db.query(PMSchedule).filter(

        PMSchedule.status == "Upcoming"

    ).all()


# ==========================================
# GET DUE PM
# ==========================================

def get_due_pm(db: Session):

    update_all_pm_status(db)

    return db.query(PMSchedule).filter(

        PMSchedule.status == "Due"

    ).all()


# ==========================================
# GET OVERDUE PM
# ==========================================

def get_overdue_pm(db: Session):

    update_all_pm_status(db)

    return db.query(PMSchedule).filter(

        PMSchedule.status == "Overdue"

    ).all()
