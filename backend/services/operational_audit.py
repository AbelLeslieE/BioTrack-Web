"""Helpers for immutable, reason-backed operational change history."""

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.models.operational_audit import OperationalAudit


def record_operational_audit(
    db: Session,
    entity_type: str,
    entity_id: str | int,
    action: str,
    reason: str,
    actor=None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> OperationalAudit:
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValueError("An audit reason is required.")
    entry = OperationalAudit(
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        reason=clean_reason,
        before_data=json.dumps(before or {}, default=str, sort_keys=True),
        after_data=json.dumps(after or {}, default=str, sort_keys=True),
        actor_username=getattr(actor, "username", None),
        actor_name=getattr(actor, "name", None) or getattr(actor, "username", None),
        actor_role=getattr(actor, "role", None),
    )
    db.add(entry)
    return entry
