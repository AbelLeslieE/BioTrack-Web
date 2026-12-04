import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.maintenance_event import MaintenanceEvent
from backend.models.operational_audit import OperationalAudit
from backend.models.request import Request
from backend.models.user import User
from backend.models.asset import Asset
from backend.routes.engineer_routes import AvailabilityUpdate, HODAcknowledgement, acknowledge_hod_escalation, update_engineer_availability
from backend.routes.request_routes import MaintenanceRequestCreate, create_request
from backend.services.engineer_dispatch import (
    assign_available_engineer,
    dispatch_waiting_calls,
    engineer_availability,
    escalate_overdue_critical_calls,
)


def engineer(username: str, role: str = "BME", **overrides) -> User:
    values = {
        "username": username,
        "name": username.replace(".", " ").title(),
        "password_hash": "test",
        "role": role,
        "is_active": True,
    }
    values.update(overrides)
    return User(**values)


def maintenance_payload(identifier: str) -> MaintenanceRequestCreate:
    return MaintenanceRequestCreate(
        department="ICU",
        location="Bed 4",
        equipment_identifier=identifier,
        equipment_name="Patient monitor",
        priority="High",
        problem_category="Breakdown",
        service_team="Biomedical",
        failure_description="Display is blank.",
    )


class EngineerDispatchTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        User.__table__.create(self.engine)
        Asset.__table__.create(self.engine)
        Request.__table__.create(self.engine)
        MaintenanceEvent.__table__.create(self.engine)
        OperationalAudit.__table__.create(self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.requester = SimpleNamespace(
            username="icu.user",
            name="ICU User",
            role="User",
            department="ICU",
        )

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_calls_use_only_free_active_engineers_from_the_matching_team(self):
        absent = engineer("bio.absent", unavailable_on=date.today())
        busy = engineer("bio.busy")
        free_one = engineer("bio.free1")
        free_two = engineer("bio.free2")
        wrong_team = engineer("it.free", role="IT")
        self.session.add_all([absent, busy, free_one, free_two, wrong_team])
        self.session.add(
            Request(
                ticket_number="BT-BUSY",
                service_team="Biomedical",
                status="In Progress",
                assigned_to_username=busy.username,
                assigned_to_name=busy.name,
            )
        )
        self.session.commit()

        first = create_request(maintenance_payload("BIO-1"), self.session, self.requester)
        second = create_request(maintenance_payload("BIO-2"), self.session, self.requester)
        third = create_request(maintenance_payload("BIO-3"), self.session, self.requester)

        self.assertIn(first["assigned_to_username"], {free_one.username, free_two.username})
        self.assertIn(second["assigned_to_username"], {free_one.username, free_two.username})
        self.assertNotEqual(first["assigned_to_username"], second["assigned_to_username"])
        self.assertFalse(third["auto_assigned"])
        waiting = self.session.query(Request).filter(Request.equipment_identifier == "BIO-3").one()
        self.assertEqual(waiting.status, "Open")
        self.assertIsNone(waiting.assigned_to_username)

    def test_marking_absent_releases_unstarted_call_and_redispatches_it(self):
        leaving = engineer("bio.leaving")
        replacement = engineer("bio.replacement")
        ticket = Request(
            ticket_number="BT-REASSIGN",
            service_team="Biomedical",
            status="Assigned",
            assigned_to_username=leaving.username,
            assigned_to_name=leaving.name,
        )
        active = Request(
            ticket_number="BT-ACTIVE",
            service_team="Biomedical",
            status="In Progress",
            assigned_to_username=leaving.username,
            assigned_to_name=leaving.name,
        )
        self.session.add_all([leaving, replacement, ticket, active])
        self.session.commit()

        result = update_engineer_availability(
            AvailabilityUpdate(absent_today=True, note="Sick leave"),
            self.session,
            leaving,
        )
        self.session.refresh(ticket)
        self.session.refresh(active)

        self.assertTrue(result["absent_today"])
        self.assertEqual(leaving.unavailable_on, date.today())
        self.assertEqual(ticket.assigned_to_username, replacement.username)
        self.assertEqual(ticket.status, "Assigned")
        self.assertEqual(active.assigned_to_username, leaving.username)
        self.assertIn("BT-REASSIGN", result["released_calls"])

    def test_yesterdays_absence_expires_without_manual_reset(self):
        returned = engineer("bio.returned", unavailable_on=date.today() - timedelta(days=1))
        self.session.add(returned)
        self.session.commit()

        result = create_request(maintenance_payload("BIO-RETURN"), self.session, self.requester)

        self.assertTrue(result["auto_assigned"])
        self.assertEqual(result["assigned_to_username"], returned.username)

    def test_registered_asset_selects_its_own_engineering_team(self):
        electrical = engineer("electrical.free", role="Electrical")
        biomedical = engineer("bio.free")
        asset = Asset(
            asset_code="ELEC-100",
            equipment_name="Isolation transformer",
            service_team="Electrical",
            department="ICU",
        )
        self.session.add_all([electrical, biomedical, asset])
        self.session.commit()
        payload = maintenance_payload("ELEC-100")
        self.assertEqual(payload.service_team, "Biomedical")

        result = create_request(payload, self.session, self.requester)

        self.assertEqual(result["assigned_to_username"], electrical.username)
        ticket = self.session.query(Request).filter(Request.equipment_identifier == "ELEC-100").one()
        self.assertEqual(ticket.service_team, "Electrical")

    def test_waiting_queue_dispatches_critical_before_lower_priorities(self):
        first = engineer("bio.one", dispatch_capacity=1)
        second = engineer("bio.two", dispatch_capacity=1)
        low = Request(ticket_number="BT-LOW", service_team="Biomedical", status="Open", priority="Low", call_received_datetime=datetime.now() - timedelta(hours=2))
        critical = Request(ticket_number="BT-CRITICAL", service_team="Biomedical", status="Open", priority="Critical", call_received_datetime=datetime.now())
        self.session.add_all([first, second, low, critical])
        self.session.commit()

        assigned = dispatch_waiting_calls(self.session, "Biomedical")

        self.assertEqual([item.ticket_number for item, _ in assigned], ["BT-CRITICAL", "BT-LOW"])
        self.assertIsNotNone(critical.assignment_due_at)
        self.assertIsNotNone(low.assignment_due_at)

    def test_least_loaded_engineer_is_preferred_with_configurable_capacity(self):
        loaded = engineer("bio.loaded", dispatch_capacity=3)
        free = engineer("bio.free", dispatch_capacity=2)
        active = Request(ticket_number="BT-ACTIVE-2", service_team="Biomedical", status="In Progress", assigned_to_username=loaded.username)
        waiting = Request(ticket_number="BT-WAIT", service_team="Biomedical", status="Open", priority="Medium")
        self.session.add_all([loaded, free, active, waiting])
        self.session.commit()

        selected = assign_available_engineer(self.session, waiting)

        self.assertEqual(selected.username, free.username)
        self.assertEqual(engineer_availability(self.session, free)["remaining_capacity"], 1)

    def test_absence_range_removes_engineer_until_period_ends(self):
        absent = engineer(
            "bio.training",
            dispatch_capacity=2,
            unavailable_from=datetime.now() - timedelta(hours=1),
            unavailable_until=datetime.now() + timedelta(hours=3),
            availability_type="Training",
        )
        self.session.add(absent)
        self.session.commit()

        state = engineer_availability(self.session, absent)

        self.assertFalse(state["available"])
        self.assertEqual(state["absence_type"], "Training")

    def test_overdue_call_escalates_to_hod_then_administrator(self):
        original = engineer("bio.original")
        replacement = engineer("bio.next")
        hod = engineer("bio.hod", role="BiomedicalHOD")
        critical = Request(
            ticket_number="BT-ESCALATE",
            service_team="Biomedical",
            status="Assigned",
            priority="Critical",
            assigned_to_username=original.username,
            assigned_to_name=original.name,
            assigned_at=datetime.now() - timedelta(minutes=20),
            assignment_due_at=datetime.now() - timedelta(minutes=10),
            assignment_count=1,
        )
        self.session.add_all([original, replacement, hod, critical])
        self.session.commit()

        result = escalate_overdue_critical_calls(self.session, "Biomedical")

        self.assertEqual(result[0]["escalated_to"], "HOD")
        self.assertEqual(critical.assigned_to_username, original.username)
        self.assertEqual(critical.escalation_count, 1)
        self.assertEqual(critical.escalation_level, 1)
        self.assertTrue(any(event.event_type == "hod_escalated" for event in critical.timeline_events))

        acknowledged = acknowledge_hod_escalation(
            critical.id,
            HODAcknowledgement(note="Contacted the assigned engineer and monitoring response"),
            self.session,
            hod,
        )
        self.assertTrue(acknowledged["success"])
        self.assertEqual(critical.hod_acknowledged_by, hod.username)

        critical.escalation_due_at = datetime.now() - timedelta(minutes=1)
        self.session.commit()
        second = escalate_overdue_critical_calls(self.session, "Biomedical")
        self.assertEqual(second[0]["escalated_to"], "Administrator")
        self.assertEqual(critical.escalation_level, 2)
        self.assertTrue(any(event.event_type == "admin_escalated" for event in critical.timeline_events))

    def test_hod_accounts_are_never_randomly_assigned_as_engineers(self):
        hod = engineer("bio.hod.only", role="BiomedicalHOD")
        waiting = Request(ticket_number="BT-HOD-NOT-ENGINEER", service_team="Biomedical", status="Open", priority="High")
        self.session.add_all([hod, waiting])
        self.session.commit()
        self.assertIsNone(assign_available_engineer(self.session, waiting))


if __name__ == "__main__":
    unittest.main()
