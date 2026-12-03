"""Immutable maintenance workflow events used by department and engineer timelines."""

from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.models.base import Base


class MaintenanceEvent(Base):
    __tablename__ = "maintenance_events"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(
        Integer,
        ForeignKey("requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type = Column(String, nullable=False, index=True)
    occurred_at = Column(DateTime, nullable=False, default=datetime.now)
    actor_username = Column(String)
    actor_name = Column(String)
    actor_role = Column(String)
    note = Column(Text)

    request = relationship("Request", back_populates="timeline_events")
