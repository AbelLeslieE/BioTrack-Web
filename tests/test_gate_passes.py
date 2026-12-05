import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.asset import Asset
from backend.models.asset_gate_pass import AssetGatePass
from backend.models.operational_audit import OperationalAudit
from backend.routes.gate_pass_routes import (
    GateMovement,
    GatePassCreate,
    GatePassDecision,
    biomedical_review,
    create_gate_pass,
    gate_pass_history,
    hod_decision,
    print_gate_pass,
    record_gate_exit,
    record_gate_return,
)


class AssetGatePassTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Asset.__table__.create(self.engine)
        AssetGatePass.__table__.create(self.engine)
        OperationalAudit.__table__.create(self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.department_user = SimpleNamespace(role="User", username="icu.user", name="ICU User", department="ICU")
        self.biomedical = SimpleNamespace(role="BME", username="bio.engineer", name="Biomedical Engineer", department="Biomedical Engineering")
        self.hod = SimpleNamespace(role="BiomedicalHOD", username="bio.hod", name="Biomedical HOD", department="Biomedical Engineering")
        self.manager = SimpleNamespace(role="Manager", username="admin", name="Administrator", department=None)
        self.asset = Asset(asset_code="LFH-BIO-001", equipment_name="Patient Monitor", manufacturer="Acme", model="M7", service_team="Biomedical", department="ICU", location="Bed 1", status="Active", serial_number="PM-001")
        self.session.add(self.asset)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _request(self):
        return create_gate_pass(
            GatePassCreate(
                asset_id=self.asset.id,
                pass_type="Returnable",
                purpose="Manufacturer repair and calibration",
                destination="Approved service centre, Kochi",
                expected_exit_at=datetime.now() + timedelta(hours=1),
                expected_return_at=datetime.now() + timedelta(days=7),
            ),
            self.session,
            self.department_user,
        )["gate_pass"]

    def test_complete_department_biomedical_hod_exit_return_workflow(self):
        request = self._request()
        self.assertRegex(request["request_number"], r"^GPR-\d{4}-\d{6}$")
        self.assertIsNone(request["pass_number"])
        self.assertEqual(request["status"], "Biomedical Review")

        biomedical_review(request["id"], GatePassDecision(approved=True, note="Asset and accessories received in Biomedical"), self.session, self.biomedical)
        row = self.session.get(AssetGatePass, request["id"])
        self.assertEqual(row.status, "Pending HOD Approval")

        result = hod_decision(request["id"], GatePassDecision(approved=True, note="External repair is authorized"), self.session, self.hod)
        self.assertRegex(result["pass_number"], r"^GP-\d{4}-\d{6}$")
        response = print_gate_pass(request["id"], self.session, self.department_user)
        self.assertEqual(response.media_type, "application/pdf")

        record_gate_exit(request["id"], GateMovement(note="Printed pass and asset checked at security"), self.session, self.biomedical)
        self.session.refresh(self.asset)
        self.assertEqual(self.asset.status, "Outside Hospital")
        record_gate_return(request["id"], GateMovement(note="Returned through main gate", return_condition="Good condition; all accessories received"), self.session, self.biomedical)
        self.session.refresh(self.asset)
        self.assertEqual(self.asset.status, "Active")
        self.assertEqual(self.session.get(AssetGatePass, request["id"]).status, "Returned")

        history = gate_pass_history(request["id"], self.session, self.department_user)
        self.assertEqual(len(history), 5)
        self.assertEqual(history[0]["action"], "gate_pass_requested")
        self.assertEqual(history[-1]["action"], "asset_returned")

    def test_hod_cannot_approve_before_biomedical_verification(self):
        request = self._request()
        with self.assertRaises(HTTPException) as caught:
            hod_decision(request["id"], GatePassDecision(approved=True, note="Attempted early approval"), self.session, self.hod)
        self.assertEqual(caught.exception.status_code, 409)

    def test_department_cannot_request_another_departments_asset(self):
        other = SimpleNamespace(role="User", username="ward.user", name="Ward User", department="Ward")
        with self.assertRaises(HTTPException) as caught:
            create_gate_pass(
                GatePassCreate(asset_id=self.asset.id, pass_type="Non-returnable", purpose="Disposal", destination="Authorized recycler"),
                self.session,
                other,
            )
        self.assertEqual(caught.exception.status_code, 403)

    def test_only_biomedical_engineer_can_forward_to_hod(self):
        request = self._request()
        with self.assertRaises(HTTPException) as caught:
            biomedical_review(request["id"], GatePassDecision(approved=True, note="Manager bypass"), self.session, self.manager)
        self.assertEqual(caught.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
