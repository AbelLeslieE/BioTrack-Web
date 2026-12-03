import unittest
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.maintenance_event import MaintenanceEvent
from backend.models.request import Request
from backend.models.user import User
from backend.models.asset import Asset
from backend.routes.engineer_routes import AvailabilityUpdate, update_engineer_availability
from backend.routes.request_routes import MaintenanceRequestCreate, create_request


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


if __name__ == "__main__":
    unittest.main()
