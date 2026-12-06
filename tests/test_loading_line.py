from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import seed
from domain.seed import NOW, REQUEST
from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime.storage import connect
from runtime.services import work


class LoadingLineTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(TemporaryDirectory())
        self.database = Path(self.folder) / "loading.sqlite3"
        seed(self.database)
        self.demand = {"request": REQUEST, "now": NOW}
        self.default = {"notice": "EAST-LIFT", "now": NOW}

    def call(self, command, fields, role="operator", key=None):
        return invoke(command, fields, role, path=self.database, request_key=key)

    def prepare(self, alternative=False, code=None):
        current = self.call("recommend-material-lots", self.demand)["offers"]
        offer = next(item for item in current if item["alternative"] is alternative)
        body = {**self.demand, "stamp": offer["stamp"], "lot": offer["lot"],
                "notice": code or self.default["notice"]}
        return self.call("prepare-pickup-notice", body)

    def load(self):
        self.prepare()
        self.call("send-pickup-notice", self.default)
        return {**self.default, "carrier": "LIFT-2", "pieces": 8}

    def test_public_view_cannot_access_carrier_receipts(self):
        receipt = self.call("confirm-pickup-load", self.load())
        self.assertEqual(receipt["pieces"], 8)
        ledger = {"carrier": "LIFT-2", "start": NOW, "stop": NOW+10}
        with self.assertRaises(BusinessError) as error:
            self.call("carrier-ledger", ledger, "viewer")
        self.assertEqual(error.exception.status, 403)
        report = self.call("carrier-ledger", ledger)
        self.assertEqual(report["weight_kg"], 72)
        self.assertEqual(report["loads"][0]["lot"], "LOT-LAKE")

    def test_concurrent_receipt_only_deducts_once(self):
        complete = self.load()

        def confirm(index):
            try:
                self.call("confirm-pickup-load", complete, key=f"LOADING-{index}")
                return "loaded"
            except BusinessError:
                return "blocked"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(confirm, range(2)))
        self.assertEqual(sorted(outcomes), ["blocked", "loaded"])
        db = connect(self.database)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(db.execute("SELECT units FROM material_lots WHERE lot='LOT-LAKE'").fetchone()[0], 4)

    def test_lazy_expiration_writes_original_cutoff_and_excludes_fulfillment(self):
        self.call("confirm-pickup-load", self.load())
        prepared = self.prepare(alternative=True, code="FALLBACK-CODE")
        self.assertEqual(self.call("expire-pickup-notices", {"now": NOW+1799})["expired"], [])
        at_cutoff = self.call("expire-pickup-notices", {"now": NOW+1800})
        self.assertEqual(at_cutoff["expired"], [{"notice": "FALLBACK-CODE", "valid_until": prepared["valid_until"]}])
        self.assertEqual(self.call("expire-pickup-notices", {"now": NOW+1801})["expired"], [])
        active = self.call("pickup-notice-status", {**self.default, "now": NOW+1801})
        self.assertEqual(active["notice"]["state"], "fulfilled")

    def test_depot_comparison_shows_current_cracked_lot_separately(self):
        initial = self.call("compare-lots", {**self.demand, "lots": ["LOT-LAKE", "LOT-HILL", "LOT-LAKE"]})
        self.assertEqual(len(initial["comparisons"]), 2)
        self.assertEqual(initial["comparisons"][1]["failure"], "carrier_payload")
        self.call("inspect-stock-lot", {"lot": "LOT-LAKE", "expected": 1, "defect": "cracked", "units": 8, "now": NOW})
        result = self.call("compare-lots", {**self.demand, "lots": ["LOT-LAKE", "LOT-HILL"]})
        self.assertEqual(result["comparisons"][0]["failure"], "unavailable_condition")
        self.assertIsNone(result["comparisons"][0]["candidate"])

    def test_manifest_is_bounded_by_actual_inventory_and_capacity(self):
        lake = {"lot": "LOT-LAKE", "district": "EAST", "depot": "LAKE", "now": NOW}
        hill = {**lake, "lot": "LOT-HILL", "depot": "HILL"}
        self.assertEqual(self.call("manifest-limit", lake)["capacity"], 12)
        self.assertEqual(self.call("manifest-limit", hill)["capacity"], 5)
        with self.assertRaisesRegex(BusinessError, "depot does not match"):
            self.call("manifest-limit", {**lake, "depot": "HILL"})

    def test_terminal_optout_survives_repeat_seed(self):
        code = self.prepare()["notice"]
        self.call("stop-material-demand", {"request": REQUEST, "expected": 1})
        self.assertEqual(seed(self.database)["result"]["request"], REQUEST)
        with self.assertRaises(BusinessError) as denial:
            self.call("send-pickup-notice", {"notice": code, "now": NOW}, key="SCHEDULED-STALE")
        self.assertEqual(denial.exception.code, "demand_closed")

    def test_send_idempotency_identifier_cannot_override_warehouse_hold(self):
        self.prepare()
        sent = self.call("send-pickup-notice", self.default, key="OLD-TOKEN")
        self.assertEqual(sent["lot"], "LOT-LAKE")
        self.call("inspect-stock-lot", {"lot": "LOT-LAKE", "expected": 1, "defect": "removed", "units": 2, "now": NOW})
        with self.assertRaises(BusinessError) as denied:
            self.call("send-pickup-notice", self.default, key="OLD-TOKEN")
        self.assertEqual(denied.exception.code, "lot_unavailable")

    def test_forgotten_depot_preference_leaves_signed_receipt(self):
        self.call("confirm-pickup-load", self.load())
        self.assertEqual(self.call("demand-profile", self.demand)["depot_preferences"][0]["pickups"], 1)
        self.call("forget-depot-preference", {**self.demand, "subscriber": "BARN-COOP", "depot": "LAKE"})
        self.assertEqual(self.call("demand-profile", self.demand)["depot_preferences"], [])
        self.assertEqual(self.call("pickup-notice-status", self.default)["load"]["pieces"], 8)

    def test_carrier_ledger_stop_timestamp_is_right_open(self):
        loaded = {**self.load(), "now": NOW+1}
        self.call("confirm-pickup-load", loaded)
        window = {"carrier": "LIFT-2", "start": NOW, "stop": NOW+1}
        self.assertEqual(self.call("carrier-ledger", window)["loads"], [])
        accepted = self.call("carrier-ledger", {**window, "stop": NOW+2})
        self.assertEqual(accepted["loads"][0]["confirmed"], NOW+1)

    def test_only_admin_can_change_substitution_on_running_service(self):
        update = {"family": "RESTILE", "origin_sku": "RT-IVORY", "substitute_sku": "RT-CREAM",
                  "grade": 4, "expected": 1, "approved": False}
        with self.assertRaises(BusinessError) as denied:
            self.call("approve-substitution", update)
        self.assertEqual(denied.exception.status, 403)
        receipt = self.call("approve-substitution", update, "admin")
        self.assertEqual(receipt["revision"], 2)
        self.assertEqual(len(self.call("recommend-material-lots", self.demand)["offers"]), 1)

    def test_expiry_listing_includes_recheck_but_excludes_removed_stock(self):
        first = {"lot": "LOT-LAKE", "expected": 1, "defect": "damp", "units": 9, "now": NOW}
        self.call("inspect-stock-lot", first)
        query = {"depot": "LAKE", "now": NOW, "within": 36000}
        soon = self.call("expiring-lots", query)["lots"]
        self.assertEqual(len(soon), 1)
        self.assertEqual(soon[0]["state"], "recheck")
        self.call("inspect-stock-lot", {**first, "expected": 2, "defect": "removed", "units": 0, "now": NOW+2})
        self.assertEqual(self.call("expiring-lots", query)["lots"], [])
        history = self.call("lot-history", {"lot": "LOT-LAKE"})
        self.assertEqual([row["defect"] for row in history["inspections"]], ["initial", "damp", "removed"])

    def test_demand_queue_hides_stopped_and_calls_due_at_inclusive_upper_end(self):
        body = {"district": "EAST", "now": NOW, "within": 35999}
        self.assertEqual(self.call("due-demands", body)["due"], [])
        body["within"] = 36000
        due = self.call("due-demands", body)
        self.assertEqual(due["due"][0]["request"], REQUEST)
        self.call("stop-material-demand", {"request": REQUEST, "expected": 1})
        self.assertEqual(self.call("due-demands", body)["due"], [])

    def test_stock_revision_cannot_reuse_signed_offer_even_with_same_quantity(self):
        offer, *_ = self.call("recommend-material-lots", self.demand)["offers"]
        cleaned = {"lot": offer["lot"], "expected": 1, "defect": "dry", "units": 12, "now": NOW}
        self.call("inspect-stock-lot", cleaned)
        with self.assertRaisesRegex(BusinessError, "stamp"):
            self.call("prepare-pickup-notice", {**self.demand, **offer, "notice": "STALE"})
        revised, *_ = self.call("recommend-material-lots", self.demand)["offers"]
        self.assertNotEqual(offer["stamp"], revised["stamp"])
        self.assertEqual(revised["versions"]["lot"], 2)

    def test_carrier_restricts_expired_route_even_with_valid_signed_notice(self):
        self.prepare()
        self.call("send-pickup-notice", self.default)
        halted = self.call("suspend-carrier-lane", {
            "depot": "LAKE", "district": "EAST", "expected": 1, "reason": "Dock shut for storm", "now": NOW+10,
        })
        self.assertEqual(halted["revision"], 2)
        with self.assertRaises(BusinessError) as denied:
            self.call("confirm-pickup-load", {**self.default, "now": NOW+12, "carrier": "LIFT-2", "pieces": 8})
        self.assertEqual(denied.exception.code, "carrier_suspension")

    def test_dispatch_notice_same_request_key_conflicts_after_body_edit(self):
        offer, *_ = self.call("recommend-material-lots", self.demand)["offers"]
        body = {**self.demand, **offer, "notice": "EAST-ONCE"}
        first = self.call("prepare-pickup-notice", body, key="INTAKE-DESK")
        second = self.call("prepare-pickup-notice", body, key="INTAKE-DESK")
        self.assertEqual(first, second)
        with self.assertRaisesRegex(BusinessError, "different body"):
            self.call("prepare-pickup-notice", {**body, "notice": "EDITED"}, key="INTAKE-DESK")
        conn = connect(self.database)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT count(*) FROM notices").fetchone()[0], 1)

    def test_foreign_depot_window_stays_empty(self):
        windows = self.call("pickup-windows", {"district": "WEST", "now": NOW, "within": 1800})
        self.assertEqual(windows["district"], "WEST")
        self.assertEqual(windows["windows"], [])
        self.assertEqual(self.call("pickup-windows", {"district": "EAST", "now": NOW, "within": 1800})["windows"][0]["start"], NOW)


    def test_background_worker_expires_stale_notices_without_changing_inventory(self):
        self.prepare()
        with patch.dict("os.environ", {"SERVICE_DATABASE": str(self.database)}):
            with patch("domain.commands.time", return_value=NOW+1800):
                work()
        result=self.call("pickup-notice-status", {**self.default, "now": NOW+1800})
        self.assertEqual(result["notice"]["state"],"canceled")
        self.assertIsNone(result["load"])
        self.assertEqual(self.call("depot-stock", {"depot":"LAKE","now":NOW+1800})["stock"][0]["units"],12)
