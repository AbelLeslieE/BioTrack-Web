import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.asset import Asset
from backend.models.inventory import Inventory
from backend.models.maintenance_event import MaintenanceEvent
from backend.models.operational_audit import OperationalAudit
from backend.models.pm_history import PMHistory
from backend.models.pm_schedule import PMSchedule
from backend.models.request import Request
from backend.models.ward_boy_task import WardBoyTask
from backend.routes.engineer_routes import SparePartUse, TicketUpdate, get_ticket, update_ticket
from backend.routes.pm_routes import reschedule_pm_visit
from backend.routes.qr_routes import _maintenance_data
from backend.routes.request_routes import RepairVerification, verify_completed_repair
from backend.schemas.pm_schema import PMReschedule


class SmartMaintenanceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Asset.__table__.create(self.engine)
        Request.__table__.create(self.engine)
        MaintenanceEvent.__table__.create(self.engine)
        OperationalAudit.__table__.create(self.engine)
        PMSchedule.__table__.create(self.engine)
        PMHistory.__table__.create(self.engine)
        Inventory.__table__.create(self.engine)
        WardBoyTask.__table__.create(self.engine)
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
                cost_change_reason="Power board replacement charge",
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
                cost_change_reason="Follow-up connector repair confirmed",
            ),
            self.session,
            self.manager,
        )
        verified = verify_completed_repair(
            ticket.ticket_number,
            RepairVerification(resolved=True, note="Tested and working normally.", response_time_score=4, repair_quality_score=5, communication_score=4, satisfaction_comment="Good service"),
            self.session,
            self.department_user,
        )
        self.assertEqual(verified["request"]["status"], "Closed")
        self.assertEqual(ticket.satisfaction_repair_quality, 5)
        event_types = [event.event_type for event in ticket.timeline_events]
        self.assertEqual(event_types.count("repair_completed"), 2)
        self.assertIn("repair_reopened", event_types)
        self.assertIn("repair_verified", event_types)

    def test_reopened_attempt_keeps_consumed_parts_and_can_add_more(self):
        asset = Asset(asset_code="BIO-FOLLOWUP", equipment_name="Monitor", service_team="Biomedical", purchase_value=1000)
        original = Inventory(bpk_number="ORIGINAL", item_name="Board", service_team="Biomedical", current_stock=5, purchase_price=20)
        additional = Inventory(bpk_number="FOLLOWUP", item_name="Cable", service_team="Biomedical", current_stock=5, purchase_price=30)
        ticket = Request(
            ticket_number="REPAIR-FOLLOWUP", department="ICU", service_team="Biomedical",
            equipment_identifier=asset.asset_code, status="In Progress", assigned_to_username="admin",
        )
        self.session.add_all([asset, original, additional, ticket])
        self.session.commit()

        original_part = SparePartUse(inventory_id=original.id, quantity=1)
        first = update_ticket(
            ticket.id, TicketUpdate(status="In Progress", spare_parts=[original_part], complete_work=True, service_cost=385, cost_change_reason="Initial board replacement"),
            self.session, self.manager,
        )
        self.assertEqual((first["cumulative_repair_cost"], first["replacement_recommended"]), (405, True))
        self.assertEqual(original.current_stock, 4)
        verify_completed_repair(
            ticket.ticket_number, RepairVerification(resolved=False, note="Fault returned"),
            self.session, self.department_user,
        )
        reopened = get_ticket(ticket.id, self.session, self.manager)
        self.assertEqual(reopened["cumulative_repair_cost"], 405)
        self.assertTrue(reopened["replacement_recommended"])
        self.assertEqual(reopened["consumed_spare_parts"], [{"inventory_id": original.id, "quantity": 1}])
        self.assertEqual(reopened["pending_spare_parts"], [])
        self.assertEqual(_maintenance_data(self.session, asset)["cumulative_repair_cost"], 405)

        for invalid_parts, invalid_cost in [([], 385), ([original_part], 380)]:
            with self.assertRaises(HTTPException) as error:
                update_ticket(ticket.id, TicketUpdate(status="In Progress", spare_parts=invalid_parts, service_cost=invalid_cost, cost_change_reason="Attempted follow-up correction"), self.session, self.manager)
            self.assertEqual(error.exception.status_code, 409)
            self.session.rollback()

        # Only the new quantities use the current inventory prices, even when
        # another unit of the same item is needed on the follow-up.
        original.purchase_price = 25
        self.session.commit()
        followup = [
            SparePartUse(inventory_id=original.id, quantity=2),
            SparePartUse(inventory_id=additional.id, quantity=1),
        ]
        progress = TicketUpdate(status="In Progress", spare_parts=followup, service_cost=395, cost_change_reason="Additional parts used after reopened fault")
        update_ticket(ticket.id, progress, self.session, self.manager)
        self.assertEqual((original.current_stock, original.reserved_stock), (4, 1))
        self.assertEqual((additional.current_stock, additional.reserved_stock), (5, 1))
        details = get_ticket(ticket.id, self.session, self.manager)
        self.assertEqual((details["parts_cost"], details["incurred_parts_cost"]), (75, 20))
        self.assertEqual(details["cumulative_repair_cost"], 405)

        completion = progress.model_copy(update={"complete_work": True})
        result = update_ticket(ticket.id, completion, self.session, self.manager)
        self.assertEqual(result["cumulative_repair_cost"], 470)
        self.assertEqual((original.current_stock, original.reserved_stock), (3, 0))
        self.assertEqual((additional.current_stock, additional.reserved_stock), (4, 0))
        with self.assertRaises(HTTPException) as error:
            update_ticket(ticket.id, completion, self.session, self.manager)
        self.assertEqual(error.exception.status_code, 409)
        self.session.rollback()
        self.assertEqual(len([e for e in ticket.timeline_events if e.event_type == "repair_completed"]), 2)

        verified = verify_completed_repair(
            ticket.ticket_number, RepairVerification(resolved=True, note="Second repair confirmed"),
            self.session, self.department_user,
        )
        self.assertEqual(verified["request"]["status"], "Closed")
        self.assertEqual(get_ticket(ticket.id, self.session, self.manager)["cumulative_repair_cost"], 470)

    def test_reopened_legacy_ticket_baselines_existing_charges_and_stock(self):
        asset = Asset(asset_code="LEGACY-REPAIR", equipment_name="Monitor", service_team="Biomedical", purchase_value=1000)
        old_item = Inventory(bpk_number="LEGACY-USED", item_name="Previously used", service_team="Biomedical", current_stock=2, purchase_price=110)
        new_item = Inventory(bpk_number="LEGACY-NEW", item_name="New part", service_team="Biomedical", current_stock=3, purchase_price=15)
        self.session.add_all([asset, old_item, new_item])
        self.session.flush()
        ticket = Request(
            ticket_number="LEGACY-REOPEN", department="ICU", service_team="Biomedical",
            equipment_identifier=asset.asset_code, status="In Progress", assigned_to_username="admin",
            stock_deducted=True, spare_parts='[{"inventory_id":%d,"quantity":1}]' % old_item.id,
            parts_cost=40, service_cost=370, reopen_count=1, reopened_at=datetime.now(), verification_status="Reopened",
        )
        self.session.add(ticket)
        self.session.commit()
        summary = get_ticket(ticket.id, self.session, self.manager)
        self.assertEqual(summary["cumulative_repair_cost"], 410)
        result = update_ticket(
            ticket.id,
            TicketUpdate(status="In Progress", complete_work=True, spare_parts=[
                SparePartUse(inventory_id=old_item.id, quantity=1),
                SparePartUse(inventory_id=new_item.id, quantity=1),
            ], cost_change_reason="Legacy repair baseline plus new part"),
            self.session, self.manager,
        )
        self.assertEqual((old_item.current_stock, new_item.current_stock), (2, 2))
        self.assertEqual((ticket.parts_cost, ticket.service_cost, result["cumulative_repair_cost"]), (55, 370, 425))

    def test_cost_aggregates_asset_identifiers_without_crossing_engineering_teams(self):
        asset = Asset(
            asset_code="BIO-MATCH", equipment_name="Monitor", service_team="Biomedical",
            serial_number="SERIAL-MATCH", equipment_no="EQUIPMENT-MATCH", purchase_value=1000,
        )
        linked = Request(
            ticket_number="TICKET-CODE", equipment_identifier=asset.asset_code, service_team="Biomedical",
            stock_deducted=True, service_cost=300, status="Closed",
        )
        linked_number = Request(
            ticket_number="TICKET-NUMBER", equipment_identifier=asset.equipment_no, service_team="Biomedical",
            stock_deducted=True, service_cost=150, status="Closed",
        )
        ticket = Request(
            ticket_number="TICKET-SERIAL", equipment_identifier=asset.serial_number, service_team="Biomedical",
            status="In Progress",
        )
        unrelated = Request(
            ticket_number="TICKET-OTHER-TEAM", equipment_identifier=asset.asset_code, service_team="IT",
            stock_deducted=True, service_cost=900, status="Closed",
        )
        self.session.add_all([asset, linked, linked_number, ticket, unrelated])
        self.session.commit()
        detail = get_ticket(ticket.id, self.session, self.manager)
        self.assertEqual((detail["asset_purchase_value"], detail["cumulative_repair_cost"]), (1000, 450))
        self.assertTrue(detail["replacement_recommended"])
        self.assertEqual(_maintenance_data(self.session, asset)["cumulative_repair_cost"], 450)


if __name__ == "__main__":
    unittest.main()
