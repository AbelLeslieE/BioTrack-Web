import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.asset import Asset
from backend.models.asset_gate_pass import AssetGatePass
from backend.models.operational_audit import OperationalAudit
from backend.routes.gate_pass_routes import (
    GateMovement,
    GatePassCreate,
    GatePassDecision,
    create_gate_pass,
    decide_gate_pass,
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
        self.manager = SimpleNamespace(role="Manager", username="admin", name="Administrator")
        self.asset = Asset(asset_code="LFH-BIO-001", equipment_name="Patient Monitor", service_team="Biomedical", department="ICU", location="Bed 1", status="Active", serial_number="PM-001")
        self.session.add(self.asset)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_approved_returnable_pass_tracks_exit_and_return(self):
        result = create_gate_pass(
            GatePassCreate(
                asset_id=self.asset.id,
                pass_type="Returnable",
                purpose="Manufacturer repair and calibration",
                destination="Approved service centre, Kochi",
                expected_exit_at=datetime.now() + timedelta(hours=1),
                expected_return_at=datetime.now() + timedelta(days=7),
            ),
            self.session,
            self.manager,
        )
        gate_pass = result["gate_pass"]
        self.assertRegex(gate_pass["pass_number"], r"^GP-\d{4}-\d{6}$")
        decide_gate_pass(gate_pass["id"], GatePassDecision(approved=True, note="Verified asset and vendor authorization"), self.session, self.manager)
        record_gate_exit(gate_pass["id"], GateMovement(note="Asset and accessories checked at security"), self.session, self.manager)
        self.session.refresh(self.asset)
        self.assertEqual(self.asset.status, "Outside Hospital")
        response = print_gate_pass(gate_pass["id"], self.session, self.manager)
        self.assertEqual(response.media_type, "application/pdf")
        record_gate_return(gate_pass["id"], GateMovement(note="Returned through main gate", return_condition="Good condition; all accessories received"), self.session, self.manager)
        self.session.refresh(self.asset)
        self.assertEqual(self.asset.status, "Active")
        self.assertEqual(self.session.query(AssetGatePass).one().status, "Returned")
        self.assertEqual(self.session.query(OperationalAudit).count(), 4)


if __name__ == "__main__":
    unittest.main()
