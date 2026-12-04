import unittest
from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models.asset import Asset
from backend.models.inventory import Inventory
from backend.models.request import Request
from backend.services.reliability_intelligence import equipment_reliability_insights, spare_part_forecast


class ReliabilityIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Asset.__table__.create(self.engine)
        Request.__table__.create(self.engine)
        Inventory.__table__.create(self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_forecast_and_replacement_recommendation_use_real_history(self):
        asset = Asset(asset_code="BIO-REPEAT", equipment_name="Monitor", service_team="Biomedical", department="ICU", purchase_value=1000)
        part = Inventory(bpk_number="BIO-CABLE", item_name="Monitor cable", service_team="Biomedical", current_stock=1, reserved_stock=0, minimum_stock=1)
        self.session.add_all([asset, part])
        self.session.flush()
        for index in range(3):
            self.session.add(Request(
                ticket_number=f"REL-{index}", equipment_identifier=asset.asset_code,
                equipment_name=asset.equipment_name, service_team="Biomedical", department="ICU",
                problem_category="Power fault", call_received_datetime=datetime.now() - timedelta(days=index * 10),
                stock_deducted=True, consumed_spare_parts=f'[{ {"inventory_id": part.id, "quantity": 1} }]'.replace("'", '"'),
                parts_cost=50, service_cost=100, final_downtime_hours=10,
            ))
        self.session.commit()

        forecast = spare_part_forecast(self.session, "Biomedical")
        self.assertTrue(forecast[0]["warning"])
        self.assertEqual(forecast[0]["used_last_90_days"], 3)
        insights = equipment_reliability_insights(self.session, "Biomedical")
        self.assertEqual(insights[0]["call_count"], 3)
        self.assertTrue(insights[0]["replacement_recommended"])
        self.assertGreaterEqual(insights[0]["repair_cost_percent"], 40)


if __name__ == "__main__":
    unittest.main()
