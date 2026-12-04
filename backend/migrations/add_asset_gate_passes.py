"""Create the auditable external asset gate-pass register."""

from sqlalchemy import inspect

from backend.database import schema_engine
from backend.models.asset_gate_pass import AssetGatePass


def migrate() -> bool:
    if "asset_gate_passes" in inspect(schema_engine).get_table_names():
        return False
    AssetGatePass.__table__.create(bind=schema_engine, checkfirst=True)
    return True


if __name__ == "__main__":
    print("updated" if migrate() else "already current")
