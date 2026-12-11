# ==========================================
# IMPORTS
# ==========================================

from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String, Text

from backend.models.base import Base


# ==========================================
# USER MODEL
# ==========================================

class User(Base):

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    username = Column(String, unique=True, nullable=False)

    password_hash = Column(String, nullable=False)

    department = Column(String)

    name = Column(String)

    email = Column(String)

    phone = Column(String)

    role = Column(String, nullable=False)

    # Department leadership is selected independently from the account's
    # working role.  Legacy engineering HOD roles remain supported so their
    # existing portals and permissions continue to work.
    is_hod = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime)

    is_active = Column(Boolean, nullable=False, default=True)

    failed_login_attempts = Column(Integer, nullable=False, default=0)

    locked_until = Column(DateTime)

    last_login_at = Column(DateTime)

    password_changed_at = Column(DateTime)

    mfa_enabled = Column(Boolean, nullable=False, default=False)

    mfa_secret = Column(Text)

    mfa_pending_secret = Column(Text)

    # Legacy one-day flag retained for compatibility with existing records.
    unavailable_on = Column(Date)
    unavailable_from = Column(DateTime)
    unavailable_until = Column(DateTime)
    availability_type = Column(String)
    availability_note = Column(Text)
    # Number of simultaneous active maintenance calls this engineer can own.
    dispatch_capacity = Column(Integer, nullable=False, default=1)
