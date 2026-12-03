"""Add smart PM scheduling, repair verification, cost, and event tracking."""

from sqlalchemy import inspect, text

from backend.database import schema_engine
from backend.models import Base  # noqa: F401


def migrate() -> bool:
    inspector = inspect(schema_engine)
    tables = set(inspector.get_table_names())
    if "requests" not in tables or "pm_schedules" not in tables:
        raise RuntimeError("Requests and PM schedules must exist before this migration.")

    request_columns = {column["name"] for column in inspector.get_columns("requests")}
    pm_columns = {column["name"] for column in inspector.get_columns("pm_schedules")}
    request_additions = {
        "service_cost": "FLOAT NOT NULL DEFAULT 0",
        "consumed_spare_parts": "TEXT",
        "incurred_parts_cost": "FLOAT",
        "incurred_service_cost": "FLOAT",
        "verification_status": "VARCHAR NOT NULL DEFAULT 'Not Required'",
        "verification_note": "TEXT",
        "verified_at": "TIMESTAMP",
        "reopened_at": "TIMESTAMP",
        "reopen_count": "INTEGER NOT NULL DEFAULT 0",
    }
    pm_additions = {
        "original_scheduled_date": "DATE",
        "rescheduled_at": "TIMESTAMP",
        "rescheduled_by": "VARCHAR",
        "reschedule_reason": "TEXT",
    }
    missing_request = {name: ddl for name, ddl in request_additions.items() if name not in request_columns}
    missing_pm = {name: ddl for name, ddl in pm_additions.items() if name not in pm_columns}
    needs_events = "maintenance_events" not in tables
    if not missing_request and not missing_pm and not needs_events:
        print("Smart maintenance workflow is already applied.")
        return False

    with schema_engine.begin() as connection:
        for name, ddl in missing_request.items():
            connection.execute(text(f'ALTER TABLE requests ADD COLUMN "{name}" {ddl}'))
        for name, ddl in missing_pm.items():
            connection.execute(text(f'ALTER TABLE pm_schedules ADD COLUMN "{name}" {ddl}'))

    if needs_events:
        Base.metadata.tables["maintenance_events"].create(bind=schema_engine, checkfirst=True)

    print("Smart PM scheduling and verified repair workflow are ready.")
    return True


if __name__ == "__main__":
    migrate()
