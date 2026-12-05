"""Run every reviewed BioTrack migration in dependency order.

Each migration is idempotent and remains directly executable for recovery.
This runner provides one canonical upgrade command so deployments cannot omit a
step when moving an existing database to the current application version.
"""

from __future__ import annotations

from importlib import import_module

from sqlalchemy import inspect, text

from backend.database import MIGRATION_DATABASE_URL, schema_engine
from backend.models import Base


MIGRATIONS = (
    "add_electrical_engineer_support",
    "separate_engineering_assets_inventory",
    "scope_inventory_bpk_to_service_team",
    "add_spare_parts_stock_consumption",
    "add_pm_department_responses",
    "add_service_operations_features",
    "add_central_store_workflow",
    "add_security_hardening",
    "add_business_office",
    "store_uploads_in_database",
    "add_procurement_finance",
    "add_quotation_details",
    "add_native_accounting",
    "add_native_banking",
    "add_native_asset_accounting",
    "add_asset_lifecycle_events",
    "add_business_controls",
    "add_smart_maintenance_workflow",
    "add_engineer_dispatch",
    "add_reliability_intelligence",
    "add_asset_gate_passes",
    "expand_gate_pass_workflow",
    "add_hod_hierarchy",
)


POSTGRES_MIGRATION_LOCK_ID = 424_946_873


def _run_registered_migrations() -> list[tuple[str, bool]]:
    """Create a current baseline, then upgrade any pre-existing legacy tables."""
    # create_all is intentionally first: a brand-new Render/Neon database has
    # no legacy tables for the historical migrations to inspect.  On an
    # existing database this only creates missing tables; it never replaces or
    # rewrites existing ones, so the ordered migrations can safely add columns
    # and constraints afterwards.
    # ``MetaData.create_all(checkfirst=True)`` performs one remote catalog
    # lookup per table.  That is needlessly expensive on a hosted database and
    # can make a Render release appear stuck.  Inspect once, then create only
    # the missing tables in dependency order without repeating existence
    # checks.
    existing_tables = set(inspect(schema_engine).get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            table.create(bind=schema_engine, checkfirst=False)
            existing_tables.add(table.name)
    results: list[tuple[str, bool]] = []
    for name in MIGRATIONS:
        module = import_module(f"backend.migrations.{name}")
        changed = bool(module.migrate())
        results.append((name, changed))
    return results


def run_all() -> list[tuple[str, bool]]:
    """Run the idempotent release migration under a PostgreSQL advisory lock."""
    if not MIGRATION_DATABASE_URL.startswith("postgresql"):
        return _run_registered_migrations()

    # Render can overlap instance startup during a zero-downtime deploy.  A
    # session-level advisory lock makes only one release instance mutate the
    # shared Postgres schema at a time while the others wait.
    with schema_engine.connect() as lock_connection:
        lock_connection.execute(
            text("SELECT pg_advisory_lock(:lock_id)"),
            {"lock_id": POSTGRES_MIGRATION_LOCK_ID},
        )
        try:
            return _run_registered_migrations()
        finally:
            lock_connection.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": POSTGRES_MIGRATION_LOCK_ID},
            )
            lock_connection.commit()


def main() -> None:
    for name, changed in run_all():
        print(f"{name}: {'updated' if changed else 'already current'}")


if __name__ == "__main__":
    main()
