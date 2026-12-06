"""Fixtures from the east dock's insulated tile desk."""
from domain import lots, needs, notices, ranking, transport
from runtime.errors import BusinessError

NOW = 2_012_000_000
REQUEST = "OFFCUT-WATER-8"


def seed(conn):
    if conn.execute("SELECT 1 FROM demands WHERE request=?", (REQUEST,)).fetchone():
        return {"request": REQUEST, "now": NOW}
    for depot, capacity in (("LAKE", 350), ("QUAYSIDE", 280), ("HILL", 50)):
        transport.set_lane(conn, {"depot": depot, "district": "EAST", "guide": "Tail-lift access only",
                                 "expected": 0, "unit": "cm", "max_width": 65, "max_length": 120,
                                 "active_from": NOW-3000, "active_to": NOW+36000, "posted": NOW-3400,
                                 "capacity_kg": capacity})
    for key, sku, depot, width, units in (
        ("LOT-LAKE", "RT-IVORY", "LAKE", 500, 12),
        ("LOT-RIVER", "RT-CREAM", "QUAYSIDE", 500, 14),
        ("LOT-WIDE", "RT-IVORY", "QUAYSIDE", 575, 20),
        ("LOT-HILL", "RT-IVORY", "HILL", 500, 10),
    ):
        lots.register(conn, {"lot": key, "family": "RESTILE", "sku": sku, "depot": depot, "unit": "mm",
                             "width": width, "length": 800, "kg_per_unit": 9, "listed_at": NOW-7200,
                             "pickup_until": NOW+36000, "units": units})
    needs.define(conn, {"request": REQUEST, "subscriber": "BARN-COOP", "family": "RESTILE",
                        "preferred": "RT-IVORY", "district": "EAST", "unit": "cm",
                        "width": 50, "length": 80, "quantity": 8, "max_age": 86400, "window_end": NOW+36000,
                        "mixed_sizes": False, "expected": 0, "now": NOW})
    ranking.approve(conn, {"family": "RESTILE", "origin_sku": "RT-IVORY", "substitute_sku": "RT-CREAM",
                           "grade": 3, "expected": 0, "approved": True})
    return {"request": REQUEST, "now": NOW}


def demo(conn):
    query = {"request": REQUEST, "now": NOW}
    before = ranking.recommend(conn, query)
    direct = before["offers"][0]
    payload = {"notice": "DOCK-1", "lot": direct["lot"], "stamp": direct["stamp"], **query}
    notices.prepare(conn, payload)
    lots.inspect(conn, {"lot": direct["lot"], "expected": 1, "defect": "damp", "units": 9, "now": NOW+1})
    try:
        notices.dispatch(conn, {**payload, "now": NOW+2})
    except BusinessError as error:
        refused = error.payload()
    else:
        raise AssertionError("Damp material was selected")
    updated = ranking.recommend(conn, {**query, "now": NOW+2})
    fallback = updated["offers"][0]
    args = {**query, "notice": "DOCK-2", "lot": fallback["lot"], "stamp": fallback["stamp"], "now": NOW+2}
    notices.prepare(conn, args)
    notices.dispatch(conn, args)
    loaded = notices.confirm(conn, {**args, "carrier": "East Dock 2", "pieces": 8, "now": NOW+5})
    return {"initial": before, "damp_lot_refusal": refused, "next": updated, "load": loaded}
