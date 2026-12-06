"""Isolated dispatch fixtures with a deterministic operational clock."""
import unittest

from runtime.storage import connect
from domain import notices, ranking, seed


class DepotCase(unittest.TestCase):
    def setUp(self):
        self.conn = connect(":memory:")
        self.addCleanup(self.conn.close)
        self.seed = seed.seed(self.conn)
        self.now = seed.NOW
        self.request = seed.REQUEST
        self.query = {"request": self.request, "now": self.now}
        self.lane = {
            "depot": "LAKE", "district": "EAST", "guide": "Truck gate three",
            "unit": "cm", "max_width": 65, "max_length": 120, "expected": 1, "posted": self.now,
            "active_from": self.now-100, "active_to": self.now+2800, "capacity_kg": 140,
        }
        self.inspection = {"lot": "LOT-LAKE", "expected": 1, "defect": "cracked", "units": 9, "now": self.now}
        self.substitution = {
            "family": "RESTILE", "origin_sku": "RT-IVORY", "substitute_sku": "RT-CREAM",
            "grade": 3, "expected": 1, "approved": False,
        }

    def offers(self):
        return ranking.recommend(self.conn, self.query)["offers"]

    def prepare(self, index=0, code="N-TEST"):
        offer = self.offers()[index]
        ticket = notices.prepare(self.conn, {**self.query, **offer, "notice": code})
        self.assertEqual(ticket["versions"], offer["versions"])
        return {"notice": code, "now": self.now}
