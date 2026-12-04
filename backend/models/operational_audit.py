"""Immutable audit entries for maintenance and PM workflow overrides."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, Text

from backend.models.base import Base


class OperationalAudit(Base):
    __tablename__ = "operational_audit"

    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String, nullable=False, index=True)
    entity_id = Column(String, nullable=False, index=True)
    action = Column(String, nullable=False, index=True)
    reason = Column(Text, nullable=False)
    before_data = Column(Text)
    after_data = Column(Text)
    actor_username = Column(String)
    actor_name = Column(String)
    actor_role = Column(String)
    created_at = Column(DateTime, nullable=False, default=datetime.now, index=True)
