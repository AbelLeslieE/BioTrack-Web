from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text

from backend.models.base import Base


class AssetGatePass(Base):
    __tablename__ = "asset_gate_passes"

    id = Column(Integer, primary_key=True, index=True)
    pass_number = Column(String, unique=True, nullable=False, index=True)
    request_number = Column(String, unique=True, index=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False, index=True)
    pass_type = Column(String, nullable=False, default="Returnable")
    purpose = Column(Text, nullable=False)
    destination = Column(String, nullable=False)
    recipient_name = Column(String)
    carrier_name = Column(String)
    vehicle_number = Column(String)
    expected_exit_at = Column(DateTime)
    expected_return_at = Column(DateTime)
    actual_exit_at = Column(DateTime)
    actual_return_at = Column(DateTime)
    return_condition = Column(Text)
    status = Column(String, nullable=False, default="Pending Approval", index=True)
    previous_asset_status = Column(String)
    requested_by = Column(String, nullable=False)
    requested_by_name = Column(String)
    requester_department = Column(String)
    biomedical_received_by = Column(String)
    biomedical_received_by_name = Column(String)
    biomedical_review_note = Column(Text)
    biomedical_received_at = Column(DateTime)
    approved_by = Column(String)
    approved_by_name = Column(String)
    approval_note = Column(Text)
    gate_exit_by = Column(String)
    gate_return_by = Column(String)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    approved_at = Column(DateTime)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
