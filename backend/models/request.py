# ==========================================
# IMPORTS
# ==========================================

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.models.base import Base


# ==========================================
# REQUEST MODEL
# ==========================================

class Request(Base):

    __tablename__ = "requests"

    id = Column(Integer, primary_key=True, index=True)

    ticket_number = Column(String, unique=True)

    department = Column(String)

    location = Column(String)

    reported_by = Column(String)
    # ==========================================
    # REQUEST OWNER
    # ==========================================

    created_by = Column(String, index=True)

    created_by_role = Column(String)

    # The maintenance discipline responsible for this request.
    service_team = Column(String, nullable=False, default="Biomedical", index=True)

    equipment_identifier = Column(String)

    equipment_name = Column(String)

    make_model = Column(String)

    priority = Column(String)

    problem_category = Column(String)

    failure_description = Column(String)

    status = Column(String, default="Open")

    assigned_to_username = Column(String, index=True)

    assigned_to_name = Column(String)

    assigned_at = Column(DateTime)
    assignment_due_at = Column(DateTime)
    accepted_at = Column(DateTime)
    assignment_count = Column(Integer, nullable=False, default=0)
    escalation_count = Column(Integer, nullable=False, default=0)
    escalation_level = Column(Integer, nullable=False, default=0)
    escalation_due_at = Column(DateTime)
    hod_escalated_at = Column(DateTime)
    hod_acknowledged_at = Column(DateTime)
    hod_acknowledged_by = Column(String)
    admin_escalated_at = Column(DateTime)
    handover_count = Column(Integer, nullable=False, default=0)
    last_escalated_at = Column(DateTime)
    last_assigned_username = Column(String)

    call_received_datetime = Column(
        DateTime,
        default=datetime.now
    )

    engineer_start_datetime = Column(DateTime)

    fixed_datetime = Column(DateTime)

    calculated_downtime_hours = Column(Float, default=0)

    manual_downtime_hours = Column(Float)

    final_downtime_hours = Column(Float, default=0)

    engineer_notes = Column(String, default="")

    work_done = Column(String, default="")

    spare_parts = Column(String, default="")

    # Legacy indicator: at least one repair completion has settled its stock.
    stock_deducted = Column(Boolean, nullable=False, default=False)

    # Active selections reserve stock for this call until completion, when the
    # reservation is converted into physical consumption.
    parts_reserved = Column(Boolean, nullable=False, default=False)

    parts_cost = Column(Float, nullable=False, default=0)

    # Non-inventory repair charges (external service, labour, travel, etc.).
    service_cost = Column(Float, nullable=False, default=0)

    # Finalized costs stay immutable while follow-up work is in progress. Null
    # marks a legacy ticket whose prior completion totals can still be inferred.
    consumed_spare_parts = Column(Text)
    incurred_parts_cost = Column(Float)
    incurred_service_cost = Column(Float)

    # A repair is not closed until the requesting department confirms it.
    verification_status = Column(String, nullable=False, default="Not Required")
    verification_note = Column(Text)
    verified_at = Column(DateTime)
    reopened_at = Column(DateTime)
    reopen_count = Column(Integer, nullable=False, default=0)

    # Optional department feedback collected only after repair verification.
    satisfaction_response_time = Column(Integer)
    satisfaction_repair_quality = Column(Integer)
    satisfaction_communication = Column(Integer)
    satisfaction_comment = Column(Text)
    satisfaction_submitted_at = Column(DateTime)
    satisfaction_submitted_by = Column(String)

    timeline_events = relationship(
        "MaintenanceEvent",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="MaintenanceEvent.occurred_at",
    )
  
