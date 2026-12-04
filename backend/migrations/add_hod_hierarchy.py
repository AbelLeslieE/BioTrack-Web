"""Add the engineer -> HOD -> administrator maintenance escalation state."""

from sqlalchemy import inspect, text

from backend.database import schema_engine


def migrate() -> bool:
    inspector = inspect(schema_engine)
    if "requests" not in inspector.get_table_names():
        raise RuntimeError("The requests table must exist before this migration.")
    columns = {column["name"] for column in inspector.get_columns("requests")}
    additions = {
        "escalation_level": "INTEGER NOT NULL DEFAULT 0",
        "escalation_due_at": "TIMESTAMP",
        "hod_escalated_at": "TIMESTAMP",
        "hod_acknowledged_at": "TIMESTAMP",
        "hod_acknowledged_by": "VARCHAR",
        "admin_escalated_at": "TIMESTAMP",
    }
    missing = {name: ddl for name, ddl in additions.items() if name not in columns}
    if not missing:
        return False
    with schema_engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f'ALTER TABLE requests ADD COLUMN "{name}" {ddl}'))
    return True


if __name__ == "__main__":
    print("updated" if migrate() else "already current")
