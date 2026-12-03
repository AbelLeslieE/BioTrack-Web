"""Add capacity-aware engineer availability and call-dispatch tracking."""

from sqlalchemy import inspect, text

from backend.database import schema_engine


def migrate() -> bool:
    inspector = inspect(schema_engine)
    if "users" not in inspector.get_table_names():
        raise RuntimeError("The users table must exist before this migration.")
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    user_additions = {
        "unavailable_on": "DATE",
        "unavailable_from": "TIMESTAMP",
        "unavailable_until": "TIMESTAMP",
        "availability_type": "VARCHAR",
        "availability_note": "TEXT",
        "dispatch_capacity": "INTEGER NOT NULL DEFAULT 1",
    }
    request_columns = {column["name"] for column in inspector.get_columns("requests")}
    request_additions = {
        "assigned_at": "TIMESTAMP",
        "assignment_due_at": "TIMESTAMP",
        "accepted_at": "TIMESTAMP",
        "assignment_count": "INTEGER NOT NULL DEFAULT 0",
        "escalation_count": "INTEGER NOT NULL DEFAULT 0",
        "handover_count": "INTEGER NOT NULL DEFAULT 0",
        "last_escalated_at": "TIMESTAMP",
        "last_assigned_username": "VARCHAR",
    }
    missing_users = {name: ddl for name, ddl in user_additions.items() if name not in user_columns}
    missing_requests = {name: ddl for name, ddl in request_additions.items() if name not in request_columns}
    if not missing_users and not missing_requests:
        print("Engineer dispatch availability is already applied.")
        return False
    with schema_engine.begin() as connection:
        for name, ddl in missing_users.items():
            connection.execute(text(f'ALTER TABLE users ADD COLUMN "{name}" {ddl}'))
        for name, ddl in missing_requests.items():
            connection.execute(text(f'ALTER TABLE requests ADD COLUMN "{name}" {ddl}'))
    print("Capacity-aware engineer dispatch and escalation tracking are ready.")
    return True


if __name__ == "__main__":
    migrate()
