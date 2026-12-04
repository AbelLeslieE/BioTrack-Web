"""Add optional satisfaction scoring and operational audit history."""

from sqlalchemy import inspect, text

from backend.database import schema_engine
from backend.models import Base  # noqa: F401


def migrate() -> bool:
    inspector = inspect(schema_engine)
    tables = set(inspector.get_table_names())
    if "requests" not in tables:
        raise RuntimeError("The requests table must exist before reliability intelligence.")

    columns = {column["name"] for column in inspector.get_columns("requests")}
    additions = {
        "satisfaction_response_time": "INTEGER",
        "satisfaction_repair_quality": "INTEGER",
        "satisfaction_communication": "INTEGER",
        "satisfaction_comment": "TEXT",
        "satisfaction_submitted_at": "TIMESTAMP",
        "satisfaction_submitted_by": "VARCHAR",
    }
    missing = {name: ddl for name, ddl in additions.items() if name not in columns}
    needs_audit = "operational_audit" not in tables
    if not missing and not needs_audit:
        print("Reliability intelligence is already applied.")
        return False

    with schema_engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f'ALTER TABLE requests ADD COLUMN "{name}" {ddl}'))
    if needs_audit:
        Base.metadata.tables["operational_audit"].create(bind=schema_engine, checkfirst=True)
    print("Reliability intelligence and operational audit history are ready.")
    return True


if __name__ == "__main__":
    migrate()
