from domain import lots, needs, notices, ranking, transport
from runtime.errors import BusinessError
from tests.desk import DepotCase


class NoticeTests(DepotCase):
    def test_signed_load_updates_inventory_and_preference_once(self):
        args = self.prepare()
        sent = notices.dispatch(self.conn, args)
        self.assertEqual(sent["qty"], 8)
        confirmed = notices.confirm(self.conn, {**args, "pieces": 8, "carrier": "Dock 1"})
        self.assertEqual((confirmed["pieces"], confirmed["remaining"], confirmed["kg"]), (8, 4, 72))
        self.assertEqual(needs.preference(self.conn, "BARN-COOP", "LAKE", self.now), 1)
        with self.assertRaisesRegex(BusinessError, "already sealed"):
            notices.confirm(self.conn, {**args, "pieces": 8, "carrier": "Dock 1"})
        self.assertEqual(lots.lot(self.conn, "LOT-LAKE")["units"], 4)

    def test_carrier_revisions_invalidate_unsent_recommendation(self):
        args = self.prepare()
        transport.set_lane(self.conn, self.lane)
        with self.assertRaisesRegex(BusinessError, "superseded"):
            notices.dispatch(self.conn, args)
        self.assertEqual(notices.report(self.conn, args)["notice"]["invalid_reason"], "stale_pick")

    def test_damaged_hold_rejects_already_sent_notice(self):
        args = self.prepare()
        notices.dispatch(self.conn, args)
        lots.inspect(self.conn, self.inspection)
        with self.assertRaisesRegex(BusinessError, "damaged"):
            notices.confirm(self.conn, {**args, "pieces": 8, "carrier": "Dock 1"})
        self.assertIsNone(notices.report(self.conn, args)["load"])

    def test_customer_stop_rejects_prepared_offer(self):
        args = self.prepare()
        needs.stop(self.conn, {"request": self.request, "expected": 1})
        with self.assertRaisesRegex(BusinessError, "Demand window is closed"):
            notices.dispatch(self.conn, args)

    def test_alternative_hold_survives_cancellation_to_control_frequency(self):
        args = self.prepare(index=1)
        notices.cancel(self.conn, args)
        offer = self.offers()[1]
        with self.assertRaisesRegex(BusinessError, "Daily alternative"):
            notices.prepare(self.conn, {**self.query, **offer, "notice": "SECOND-ALT"})

    def test_carrier_wrong_count_does_not_reduce_availability(self):
        args = self.prepare()
        notices.dispatch(self.conn, args)
        with self.assertRaisesRegex(BusinessError, "count does not match"):
            notices.confirm(self.conn, {**args, "pieces": 7, "carrier": "Dock 1"})
        self.assertEqual(lots.lot(self.conn, "LOT-LAKE")["units"], 12)
        self.assertEqual(notices.report(self.conn, args)["notice"]["state"], "sent")

    def test_retracted_substitution_cannot_dispatch(self):
        args = self.prepare(index=1)
        ranking.approve(self.conn, self.substitution)
        with self.assertRaises(BusinessError) as denied:
            notices.dispatch(self.conn, args)
        self.assertEqual(denied.exception.code, "unapproved_sku")
