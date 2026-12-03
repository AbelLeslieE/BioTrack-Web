import unittest
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.asset import Asset
from backend.models.maintenance_event import MaintenanceEvent
from backend.models.pm_schedule import PMSchedule
from backend.models.request import Request
from backend.routes.engineer_routes import TicketUpdate, update_ticket
from backend.routes.pm_routes import reschedule_pm_visit
from backend.routes.request_routes import RepairVerification, verify_completed_repair
from backend.schemas.pm_schema import PMReschedule


class SmartMaintenanceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Asset.__table__.create(self.engine)
        Request.__table__.create(self.engine)
        MaintenanceEvent.__table__.create(self.engine)
        PMSchedule.__table__.create(self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.manager = SimpleNamespace(role="Manager", username="admin", name="Administrator")
        self.department_user = SimpleNamespace(
            role="User",
            username="icu-user",
            name="ICU User",
            department="ICU",
        )

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_pm_reschedule_resets_department_confirmation(self):
        asset = Asset(
            asset_code="BIO-PM-1",
            equipment_name="Ventilator",
            service_team="Biomedical",
            department="ICU",
        )
        self.session.add(asset)
        self.session.flush()
        original_date = date.today() + timedelta(days=8)
        new_date = original_date + timedelta(days=5)
        schedule = PMSchedule(
            asset_id=asset.id,
            department="ICU",
            scheduled_date=original_date,
            frequency_days=90,
            department_response="Approved",
        )
        self.session.add(schedule)
        self.session.commit()

        result = reschedule_pm_visit(
            schedule.id,
            PMReschedule(scheduled_date=new_date, reason="ICU requested another day"),
            self.session,
            self.manager,
        )

        self.assertTrue(result["success"])
        self.assertEqual(schedule.original_scheduled_date, original_date)
        self.assertEqual(schedule.scheduled_date, new_date)
        self.assertEqual(schedule.department_response, "Pending")
        self.assertEqual(schedule.rescheduled_by, "Administrator")

    def test_department_can_reopen_then_verify_a_repair(self):
        asset = Asset(
            asset_code="BIO-COST-1",
            equipment_name="Patient monitor",
            service_team="Biomedical",
            department="ICU",
            purchase_value=1000,
        )
        ticket = Request(
            ticket_number="BT-2026-000001",
            created_by="icu-user",
            department="ICU",
            equipment_identifier="BIO-COST-1",
            equipment_name="Patient monitor",
            service_team="Biomedical",
            status="In Progress",
            assigned_to_username="admin",
            assigned_to_name="Administrator",
        )
        self.session.add_all([asset, ticket])
        self.session.commit()

        completion = update_ticket(
            ticket.id,
            TicketUpdate(
                status="In Progress",
                work_done="Replaced the failed power board.",
                complete_work=True,
                service_cost=401,
            ),
            self.session,
            self.manager,
        )
        self.assertEqual(ticket.status, "Awaiting Verification")
        self.assertTrue(completion["replacement_recommended"])
        self.assertEqual(ticket.verification_status, "Pending")

        reopened = verify_completed_repair(
            ticket.ticket_number,
            RepairVerification(resolved=False, note="Display still switches off."),
            self.session,
            self.department_user,
        )
        self.assertEqual(reopened["request"]["status"], "In Progress")
        self.assertEqual(ticket.reopen_count, 1)
        self.assertIsNone(ticket.fixed_datetime)

        update_ticket(
            ticket.id,
            TicketUpdate(
                status="In Progress",
                work_done="Secured the power connector and tested under load.",
                complete_work=True,
                service_cost=401,
            ),
            self.session,
            self.manager,
        )
        verified = verify_completed_repair(
            ticket.ticket_number,
            RepairVerification(resolved=True, note="Tested and working normally."),
            self.session,
            self.department_user,
        )
        self.assertEqual(verified["request"]["status"], "Closed")
        event_types = [event.event_type for event in ticket.timeline_events]
        self.assertEqual(event_types.count("repair_completed"), 2)
        self.assertIn("repair_reopened", event_types)
        self.assertIn("repair_verified", event_types)


if __name__ == "__main__":
    unittest.main()
