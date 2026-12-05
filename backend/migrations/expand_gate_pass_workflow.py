"""Expand outward asset requests into Department -> Biomedical -> HOD gate passes."""

from sqlalchemy import inspect, text

from backend.database import schema_engine


def migrate() -> bool:
    inspector = inspect(schema_engine)
    if "asset_gate_passes" not in inspector.get_table_names():
        raise RuntimeError("The asset_gate_passes table must exist before this migration.")
    columns = {column["name"] for column in inspector.get_columns("asset_gate_passes")}
    additions = {
        "request_number": "VARCHAR",
        "requester_department": "VARCHAR",
        "biomedical_received_by": "VARCHAR",
        "biomedical_received_by_name": "VARCHAR",
        "biomedical_review_note": "TEXT",
        "biomedical_received_at": "TIMESTAMP",
    }
    missing = {name: ddl for name, ddl in additions.items() if name not in columns}
    changed = bool(missing)
    with schema_engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f'ALTER TABLE asset_gate_passes ADD COLUMN "{name}" {ddl}'))
        connection.execute(text("UPDATE asset_gate_passes SET request_number = pass_number WHERE request_number IS NULL"))
        connection.execute(text("UPDATE asset_gate_passes SET status = 'Biomedical Review' WHERE status = 'Pending Approval'"))
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_asset_gate_passes_request_number ON asset_gate_passes(request_number)"))
    return changed


if __name__ == "__main__":
    print("updated" if migrate() else "already current")
