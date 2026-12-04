import asyncio
from datetime import date, timedelta
from types import SimpleNamespace
import unittest

from fastapi import FastAPI, Header
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth import get_current_user
from backend.database import get_db
from backend.models.asset import Asset
from backend.models.pm_history import PMHistory
from backend.models.pm_schedule import PMSchedule
from backend.models.operational_audit import OperationalAudit
from backend.routes.pm_routes import department_user_router, router

from test_http_integration import asgi_request


class PMWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        for model in (Asset, PMSchedule, PMHistory, OperationalAudit):
            model.__table__.create(self.engine)

        self.Session = sessionmaker(bind=self.engine)
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.include_router(department_user_router)

        def request_db():
            with self.Session() as session:
                yield session

        def test_user(x_role: str = Header()):
            return SimpleNamespace(
                id=44,
                role=x_role,
                name="Synthetic Engineer",
                username="audit.synthetic",
                department="ICU" if x_role == "User" else None,
            )

        self.app.dependency_overrides[get_db] = request_db
        self.app.dependency_overrides[get_current_user] = test_user

        self.date = date.today() + timedelta(days=7)
        self.next_date = date.today() + timedelta(days=90)
        self.ids = {}
        with self.Session() as session:
            for team in ("Biomedical", "Electrical", "IT"):
                asset = Asset(
                    asset_code=f"AUDIT-{team}",
                    equipment_name=f"Synthetic {team} asset",
                    department="ICU",
                    service_team=team,
                )
                session.add(asset)
                session.flush()
                schedule = PMSchedule(
                    asset_id=asset.id,
                    department="ICU",
                    scheduled_date=self.date,
                    frequency_days=90,
                )
                session.add(schedule)
                session.flush()
                self.ids[team] = schedule.id
            session.commit()

    def tearDown(self):
        self.engine.dispose()

    def request(self, method, path, role, payload=None):
        return asyncio.run(asgi_request(
            self.app, method, path, payload=payload, headers={"x-role": role}
        ))

    def complete(self, schedule_id, scheduled_date, role="Manager"):
        return self.request("POST", f"/api/pm/{schedule_id}/complete", role, {
            "scheduled_date": scheduled_date.isoformat(),
            "remarks": "Checklist verified.",
        })

    def respond(self, schedule_id, scheduled_date, response):
        return self.request("POST", f"/api/user/pm-schedule/{schedule_id}/response", "User", {
            "scheduled_date": scheduled_date.isoformat(),
            "response": response,
            "note": "Department scheduling response.",
        })

    def test_engineers_see_only_their_team_and_cannot_complete_other_teams_pm(self):
        for role in ("IT", "Electrical"):
            response = self.request("GET", "/api/pm/all", role)
            self.assertEqual(response.status_code, 200)
            self.assertEqual([row["service_team"] for row in response.json()], [role])
            self.assertEqual(self.complete(self.ids["Biomedical"], self.date, role).status_code, 404)

    def test_decline_blocks_completion_and_reschedule_requires_fresh_confirmation(self):
        schedule_id = self.ids["IT"]
        self.assertEqual(self.respond(schedule_id, self.date, "Denied").status_code, 200)
        self.assertEqual(self.complete(schedule_id, self.date, "IT").status_code, 409)
        with self.Session() as db:
            self.assertEqual(db.query(PMHistory).count(), 0)

        new_date = self.date + timedelta(days=2)
        rescheduled = self.request("PATCH", f"/api/pm/{schedule_id}/reschedule", "IT", {
            "scheduled_date": new_date.isoformat(),
            "reason": "Moved at the department's request.",
        })
        self.assertEqual(rescheduled.status_code, 200)
        self.assertEqual(rescheduled.json()["schedule"]["department_response"], "Pending")
        self.assertEqual(self.respond(schedule_id, self.date, "Approved").status_code, 409)
        self.assertEqual(self.complete(schedule_id, self.date, "IT").status_code, 409)
        self.assertEqual(self.respond(schedule_id, new_date, "Approved").status_code, 200)
        self.assertEqual(self.complete(schedule_id, new_date, "IT").status_code, 200)
        with self.Session() as db:
            previous = db.get(PMSchedule, schedule_id)
            self.assertEqual(previous.department_response, "Approved")
            self.assertEqual(previous.original_scheduled_date, self.date)
            self.assertEqual(previous.reschedule_reason, "Moved at the department's request.")
            history = db.query(PMHistory).one()
            self.assertEqual(history.scheduled_date, new_date)
            self.assertEqual(history.engineer_id, 44)
            self.assertEqual(history.remarks, "Checklist verified.")

    def test_retry_does_not_complete_new_cycle_and_completed_visit_cannot_be_deleted(self):
        schedule_id = self.ids["Biomedical"]
        completed = self.complete(schedule_id, self.date)
        self.assertEqual(completed.status_code, 200, completed.body)
        following = completed.json()["next_schedule_id"]
        self.assertNotEqual(following, schedule_id)
        self.assertEqual(self.complete(schedule_id, self.date).status_code, 409)
        self.assertEqual(self.request("DELETE", f"/api/pm/{schedule_id}", "Manager").status_code, 409)

        with self.Session() as db:
            history = db.query(PMHistory).one()
            self.assertEqual(history.pm_schedule_id, schedule_id)
            self.assertEqual(db.get(PMSchedule, schedule_id).status, "Completed")
            next_schedule = db.get(PMSchedule, following)
            self.assertEqual(next_schedule.scheduled_date, self.next_date)
            self.assertEqual(next_schedule.status, "Upcoming")
            self.assertEqual(next_schedule.department_response, "Pending")

        self.assertEqual(self.request("DELETE", f"/api/pm/{following}", "Manager").status_code, 200)
        with self.Session() as db:
            self.assertIsNone(db.get(PMSchedule, following))
            self.assertEqual(db.query(PMHistory).count(), 1)


if __name__ == "__main__":
    unittest.main()
