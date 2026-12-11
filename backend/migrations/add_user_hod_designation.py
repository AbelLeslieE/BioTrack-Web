"""Store department-head designation independently from the login role."""

from sqlalchemy import inspect, text

from backend.database import schema_engine


LEGACY_HOD_ROLES = ("BiomedicalHOD", "ElectricalHOD", "ITHOD")


def migrate() -> bool:
    inspector = inspect(schema_engine)
    if "users" not in inspector.get_table_names():
        raise RuntimeError("The users table must exist before this migration.")

    columns = {column["name"] for column in inspector.get_columns("users")}
    changed = "is_hod" not in columns
    with schema_engine.begin() as connection:
        if changed:
            connection.execute(text("ALTER TABLE users ADD COLUMN is_hod BOOLEAN NOT NULL DEFAULT FALSE"))
        connection.execute(
            text(
                "UPDATE users SET is_hod = TRUE "
                "WHERE role IN ('BiomedicalHOD', 'ElectricalHOD', 'ITHOD') "
                "AND (is_hod IS NULL OR is_hod = FALSE)"
            )
        )

    print("Department HOD designation is ready." if changed else "Department HOD designation is already applied.")
    return changed


if __name__ == "__main__":
    migrate()
