from domain import lots, needs, ranking
from runtime.errors import BusinessError
from tests.desk import DepotCase


class RankingTests(DepotCase):
    def test_mismatched_width_and_truck_capacity_rejected_before_scoring(self):
        result = ranking.recommend(self.conn, self.query)
        self.assertEqual(result["filtered"], {"carrier_payload": 1, "mismatched_dimensions": 1})
        self.assertEqual([item["lot"] for item in result["offers"]], ["LOT-LAKE", "LOT-RIVER"])

    def test_revoked_alternative_no_longer_in_candidates(self):
        ranking.approve(self.conn, self.substitution)
        current = ranking.recommend(self.conn, self.query)
        self.assertEqual([item["lot"] for item in current["offers"]], ["LOT-LAKE"])
        self.assertEqual(current["filtered"]["unapproved_sku"], 1)

    def test_malformed_self_replacement_cannot_be_approved(self):
        with self.assertRaisesRegex(BusinessError, "change SKU"):
            ranking.approve(self.conn, {**self.substitution, "substitute_sku": "RT-IVORY"})
        self.assertEqual(len(self.offers()), 2)

    def test_diversified_results_prefers_first_offer_each_depot(self):
        items = [{"depot": d, "lot": l, "score": s, "alternative": a, "pickup_until": 100}
                 for d, l, s, a in [("A","A9",9,False), ("A","A8",8,False), ("B","B7",7,True)]]
        observed = ranking.pick_diverse(items, True)
        self.assertEqual([item["lot"] for item in observed], ["A9", "B7", "A8"])

    def test_exploration_is_scoped_by_subscriber_utc_day(self):
        demand = needs.get(self.conn, self.request)
        self.assertTrue(ranking.explore_available(self.conn, demand, self.now))
        self.prepare(index=1)
        self.assertFalse(ranking.explore_available(self.conn, demand, self.now))
        self.assertTrue(ranking.explore_available(self.conn, demand, self.now+86400))

    def test_foreign_material_family_not_eligible_for_signed_recommendation(self):
        candidate = dict(lots.lot(self.conn, "LOT-RIVER"))
        demand = needs.get(self.conn, self.request)
        offer, reason = ranking.suitability(self.conn, demand, set(), {**candidate, "family": "PLASTIC"}, self.now)
        self.assertIsNone(offer)
        self.assertEqual(reason, "material_family")
