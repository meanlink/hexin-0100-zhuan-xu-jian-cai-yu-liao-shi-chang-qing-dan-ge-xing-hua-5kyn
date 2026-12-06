from domain import lots, transport
from runtime.errors import BusinessError
from tests.desk import DepotCase


class TransportTests(DepotCase):
    def test_orientation_can_fit_turned_pallet(self):
        bulletin = transport.set_lane(self.conn, {**self.lane, "max_width": 81, "max_length": 51})
        self.assertEqual(bulletin["revision"], 2)
        frame = transport.match(self.conn, "LAKE", "EAST", self.now, lots.LoadShape(500, 800, 8, 72))
        self.assertIsNone(frame.reason)

    def test_weight_rejected_even_when_geometry_fits(self):
        reply = transport.match(self.conn, "HILL", "EAST", self.now, lots.LoadShape(500, 800, 8, 72))
        self.assertEqual(reply.reason, "carrier_payload")

    def test_window_expired_on_exact_last_second(self):
        frame = transport.match(self.conn, "LAKE", "EAST", self.now+36000, lots.LoadShape(500, 800, 1, 9))
        self.assertEqual(frame.reason, "outside_pickup_window")

    def test_suspend_increments_version_and_records_bulletin(self):
        transport.suspend(self.conn, {"depot": "LAKE", "district": "EAST", "expected": 1,
                                      "reason": "Loading bay flooded", "now": self.now})
        state = transport.state(self.conn, {"depot": "LAKE", "district": "EAST"})
        self.assertEqual(state["lane"]["revision"], 2)
        self.assertEqual(state["bulletins"][0]["message"], "Loading bay flooded")
        denied = transport.match(self.conn, "LAKE", "EAST", self.now, lots.LoadShape(500, 800, 1, 9))
        self.assertEqual(denied.reason, "carrier_suspension")

    def test_stale_publication_cannot_reopen_suspended_lane(self):
        transport.suspend(self.conn, {"depot": "LAKE", "district": "EAST", "expected": 1,
                                      "reason": "Lift fault", "now": self.now})
        with self.assertRaisesRegex(BusinessError, "edited"):
            transport.set_lane(self.conn, self.lane)
        route = transport.route(self.conn, "LAKE", "EAST")
        self.assertTrue(route["suspended"])

    def test_pickup_window_view_is_clipped_to_requested_period(self):
        report = transport.pickup_windows(self.conn, {"district": "EAST", "now": self.now, "within": 1800})
        self.assertEqual(len(report["windows"]), 3)
        self.assertEqual({item["start"] for item in report["windows"]}, {self.now})
        self.assertEqual({item["end"] for item in report["windows"]}, {self.now+1800})
