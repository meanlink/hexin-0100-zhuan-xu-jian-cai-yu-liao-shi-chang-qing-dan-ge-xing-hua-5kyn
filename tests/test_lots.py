from domain import lots
from runtime.errors import BusinessError
from tests.desk import DepotCase


class StockTests(DepotCase):
    def test_stock_window_has_right_open_upper_bound(self):
        exact_end = self.now + 36000
        self.assertEqual(len(lots.supply(self.conn, "RESTILE", exact_end-1)), 4)
        self.assertEqual(lots.supply(self.conn, "RESTILE", exact_end), [])
        outlet = lots.depot_report(self.conn, {"depot": "LAKE", "now": exact_end})
        self.assertEqual(outlet["stock"][0]["collection_state"], "expired")

    def test_cracked_lot_is_removed_from_online_supply(self):
        update = lots.inspect(self.conn, self.inspection)
        self.assertEqual((update["state"], update["units"]), ("recheck", 9))
        remaining = {offer["lot"] for offer in lots.supply(self.conn, "RESTILE", self.now)}
        self.assertNotIn(self.inspection["lot"], remaining)

    def test_terminal_withdrawal_requires_new_lot_identifier(self):
        lots.inspect(self.conn, {**self.inspection, "defect": "removed"})
        with self.assertRaisesRegex(BusinessError, "already removed"):
            lots.inspect(self.conn, {**self.inspection, "defect": "dry", "expected": 2})
        state = lots.lot(self.conn, self.inspection["lot"])
        self.assertEqual(state["revision"], 2)

    def test_reinspection_cannot_add_broken_pieces(self):
        lots.inspect(self.conn, self.inspection)
        with self.assertRaisesRegex(BusinessError, "cannot restore"):
            lots.inspect(self.conn, {**self.inspection, "defect": "dry", "expected": 2, "units": 10})
        state = lots.lot(self.conn, self.inspection["lot"])
        self.assertEqual((state["units"], state["state"]), (9, "recheck"))

    def test_reinspection_cannot_precede_previous_survey(self):
        lots.inspect(self.conn, self.inspection)
        with self.assertRaisesRegex(BusinessError, "outside"):
            lots.inspect(self.conn, {**self.inspection, "expected": 2, "now": self.now-1})

    def test_shape_computes_loading_weight_per_piece(self):
        shape = lots.shape(lots.lot(self.conn, "LOT-LAKE"), 8)
        self.assertEqual((shape.width, shape.length, shape.kg, shape.pieces), (500, 800, 72, 8))

    def test_non_metric_or_boolean_quantity_refused(self):
        with self.assertRaisesRegex(BusinessError, "limited"):
            lots.measure({"width": 40, "unit": "in"}, "width")
        with self.assertRaisesRegex(BusinessError, "integer"):
            lots.measure({"width": True, "unit": "cm"}, "width")
