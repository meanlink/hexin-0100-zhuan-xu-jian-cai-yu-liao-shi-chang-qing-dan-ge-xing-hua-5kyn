from domain import lots, needs
from runtime.errors import BusinessError
from tests.desk import DepotCase


class NeedTests(DepotCase):
    def record(self, **changes):
        return needs.define(self.conn, {
            "request": self.request, "subscriber": "BARN-COOP", "family": "RESTILE", "preferred": "RT-IVORY",
            "district": "EAST", "unit": "cm", "width": 50, "length": 80,
            "quantity": 8, "max_age": 10000, "window_end": self.now+10000,
            "now": self.now, "expected": 1, "mixed_sizes": False, **changes,
        })

    def test_normalized_dimensions_allow_pack_rotation(self):
        self.record(width=80, length=50)
        demand, omitted = needs.demand_context(self.conn, self.request, self.now)
        record = lots.lot(self.conn, "LOT-LAKE")
        self.assertIsNone(needs.rejected_by_need(demand, record, self.now, omitted))

    def test_no_silent_size_mix_around_five_percent_boundary(self):
        self.record(width=51)
        demand, omitted = needs.demand_context(self.conn, self.request, self.now)
        lot = lots.lot(self.conn, "LOT-LAKE")
        self.assertEqual(needs.rejected_by_need(demand, lot, self.now, omitted), "mismatched_dimensions")
        self.record(width=51, expected=2, mixed_sizes=True)
        demand, omitted = needs.demand_context(self.conn, self.request, self.now)
        self.assertIsNone(needs.rejected_by_need(demand, lot, self.now, omitted))

    def test_storage_age_separates_current_condition_from_customer_rule(self):
        self.record(max_age=4200, window_end=self.now+4000)
        demand, omit = needs.demand_context(self.conn, self.request, self.now)
        lot = lots.lot(self.conn, "LOT-LAKE")
        self.assertEqual(needs.rejected_by_need(demand, lot, self.now, omit), "lot_age")

    def test_subscriber_stop_rejects_active_request(self):
        result = needs.stop(self.conn, {"request": self.request, "expected": 1})
        self.assertEqual(result["revision"], 2)
        with self.assertRaisesRegex(BusinessError, "closed"):
            needs.demand_context(self.conn, self.request, self.now)

    def test_other_subscriber_cannot_take_over_request(self):
        with self.assertRaisesRegex(BusinessError, "owner"):
            self.record(subscriber="WEST-DESK")
        self.assertEqual(needs.get(self.conn, self.request)["subscriber"], "BARN-COOP")

    def test_depot_optout_precedes_preference(self):
        needs.record_pickup(self.conn, "BARN-COOP", "LAKE", self.now-60)
        self.record(exclude_depots=["LAKE"])
        demand, omit = needs.demand_context(self.conn, self.request, self.now)
        lot = lots.lot(self.conn, "LOT-LAKE")
        self.assertEqual(needs.preference(self.conn, "BARN-COOP", "LAKE", self.now), 1)
        self.assertEqual(needs.rejected_by_need(demand, lot, self.now, omit), "depot_optout")

    def test_pickup_preference_decays_only_after_week(self):
        for at in (self.now-120, self.now-60, self.now):
            needs.record_pickup(self.conn, "BARN-COOP", "LAKE", at)
        self.assertEqual(needs.preference(self.conn, "BARN-COOP", "LAKE", self.now+604799), 3)
        self.assertEqual(needs.preference(self.conn, "BARN-COOP", "LAKE", self.now+604800), 2)
