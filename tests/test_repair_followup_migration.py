import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect, text

from backend.migrations import add_smart_maintenance_workflow as migration


class RepairFollowupMigrationTests(unittest.TestCase):
    def test_adds_columns_to_database_with_smart_maintenance_already_applied(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.execute(text("""
                CREATE TABLE requests (
                    id INTEGER PRIMARY KEY,
                    service_cost FLOAT NOT NULL DEFAULT 0,
                    verification_status VARCHAR NOT NULL DEFAULT 'Not Required',
                    verification_note TEXT, verified_at TIMESTAMP,
                    reopened_at TIMESTAMP, reopen_count INTEGER NOT NULL DEFAULT 0
                )
            """))
            connection.execute(text("""
                CREATE TABLE pm_schedules (
                    id INTEGER PRIMARY KEY,
                    original_scheduled_date DATE, rescheduled_at TIMESTAMP,
                    rescheduled_by VARCHAR, reschedule_reason TEXT
                )
            """))
            connection.execute(text("CREATE TABLE maintenance_events (id INTEGER PRIMARY KEY)"))
            connection.execute(text("INSERT INTO requests (id, service_cost, reopen_count) VALUES (1, 450, 1)"))

        with patch.object(migration, "schema_engine", engine):
            self.assertTrue(migration.migrate())
            self.assertFalse(migration.migrate())
        self.assertTrue(
            {"consumed_spare_parts", "incurred_parts_cost", "incurred_service_cost"}
            <= {column["name"] for column in inspect(engine).get_columns("requests")}
        )
        with engine.connect() as connection:
            row = connection.execute(text("""
                SELECT service_cost, reopen_count, consumed_spare_parts, incurred_parts_cost,
                       incurred_service_cost FROM requests WHERE id=1
            """)).one()
        self.assertEqual(tuple(row), (450, 1, None, None, None))
