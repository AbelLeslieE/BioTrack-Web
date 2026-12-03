"""Add date-based engineer availability for automatic call dispatch."""

from sqlalchemy import inspect, text

from backend.database import schema_engine


def migrate() -> bool:
    inspector = inspect(schema_engine)
    if "users" not in inspector.get_table_names():
        raise RuntimeError("The users table must exist before this migration.")
    columns = {column["name"] for column in inspector.get_columns("users")}
    additions = {
        "unavailable_on": "DATE",
        "availability_note": "TEXT",
    }
    missing = {name: ddl for name, ddl in additions.items() if name not in columns}
    if not missing:
        print("Engineer dispatch availability is already applied.")
        return False
    with schema_engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f'ALTER TABLE users ADD COLUMN "{name}" {ddl}'))
    print("Engineer availability and automatic dispatch are ready.")
    return True


if __name__ == "__main__":
    migrate()
