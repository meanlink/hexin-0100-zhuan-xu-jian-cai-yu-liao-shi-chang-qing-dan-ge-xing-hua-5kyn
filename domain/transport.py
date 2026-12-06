"""Versioned local carrier slot rules, including suspended routes."""
from dataclasses import dataclass

from domain import lots
from runtime.errors import BusinessError


@dataclass(frozen=True)
class Match:
    lane: object
    reason: str | None


def route(conn, depot, district):
    return conn.execute(
        "SELECT * FROM lanes WHERE depot=? AND district=?", (depot, district)
    ).fetchone()


def set_lane(conn, fields, role=None):
    depot, district = lots.text(fields, "depot"), lots.text(fields, "district")
    expected = lots.whole(fields, "expected")
    old = route(conn, depot, district)
    head = old["revision"] if old else 0
    if expected != head:
        raise BusinessError("Carrier route version was edited")
    stamp = lots.whole(fields, "posted", 1)
    begin, end = lots.whole(fields, "active_from", 1), lots.whole(fields, "active_to", 1)
    if not begin < end or stamp >= end or end - begin > 14*86400:
        raise BusinessError("Route windows expire within fourteen days", 400)
    description = lots.text(fields, "guide", 240)
    max_width, max_length = lots.measure(fields, "max_width"), lots.measure(fields, "max_length")
    capacity = lots.whole(fields, "capacity_kg", 1, 2000)
    conn.execute(
        "INSERT INTO lanes VALUES(?,?,?,?,?,?,?,?,?,0) ON CONFLICT(depot,district) DO UPDATE SET "
        "revision=excluded.revision,guide=excluded.guide,max_width=excluded.max_width,"
        "max_length=excluded.max_length,capacity_kg=excluded.capacity_kg,active_from=excluded.active_from,"
        "active_to=excluded.active_to,suspended=0",
        (depot, district, head+1, description, max_width, max_length, capacity, begin, end)
    )
    conn.execute("INSERT INTO lane_bulletins VALUES(?,?,?,?,?)", (depot, district, head+1, description, stamp))
    return {"depot": depot, "district": district, "revision": head+1, "active_to": end}


def suspend(conn, fields, role=None):
    depot, district = lots.text(fields, "depot"), lots.text(fields, "district")
    row = route(conn, depot, district)
    expected = lots.whole(fields, "expected", 1)
    if not row or row["revision"] != expected or row["suspended"]:
        raise BusinessError("Route is not at a suspendable version")
    now = lots.whole(fields, "now", 1)
    summary = lots.text(fields, "reason", 250)
    last = conn.execute("SELECT max(at) FROM lane_bulletins WHERE depot=? AND district=?",
                        (depot, district)).fetchone()[0]
    if now < last:
        raise BusinessError("Report cannot predate latest carrier bulletin")
    conn.execute("UPDATE lanes SET suspended=1,revision=revision+1 WHERE depot=? AND district=?",
                 (depot, district))
    conn.execute("INSERT INTO lane_bulletins VALUES(?,?,?,?,?)", (depot, district, expected+1, summary, now))
    return {"depot": depot, "district": district, "revision": expected+1, "suspended": True}


def match(conn, depot, district, now, load):
    item = route(conn, depot, district)
    if not item:
        return Match(None, "no_route")
    if item["suspended"]:
        return Match(item, "carrier_suspension")
    if not item["active_from"] <= now < item["active_to"]:
        return Match(item, "outside_pickup_window")
    normal = load.width <= item["max_width"] and load.length <= item["max_length"]
    turned = load.length <= item["max_width"] and load.width <= item["max_length"]
    if not (normal or turned):
        return Match(item, "loading_shape")
    if load.kg > item["capacity_kg"]:
        return Match(item, "carrier_payload")
    return Match(item, None)


def state(conn, fields, role=None):
    depot, district = lots.text(fields, "depot"), lots.text(fields, "district")
    current = route(conn, depot, district)
    if not current:
        raise BusinessError("Carrier lane not found", 404)
    events = conn.execute("SELECT revision,message,at FROM lane_bulletins WHERE depot=? AND district=? "
                          "ORDER BY revision DESC LIMIT 8", (depot, district))
    return {"lane": dict(current), "bulletins": [dict(row) for row in events]}


def pickup_windows(conn, fields, role=None):
    district = lots.text(fields, "district")
    now = lots.whole(fields, "now", 1)
    limit = lots.whole(fields, "within", 1, 86400)
    start, end = now, now + limit
    rows = conn.execute(
        "SELECT * FROM lanes WHERE district=? AND suspended=0 AND active_to>? AND active_from<? "
        "ORDER BY active_from,depot", (district, start, end)
    )
    clipped = [
        {"depot": row["depot"], "start": max(row["active_from"], start),
         "end": min(row["active_to"], end), "revision": row["revision"], "weight": row["capacity_kg"],
         "rectangle_mm": [row["max_width"], row["max_length"]]}
        for row in rows
    ]
    return {"district": district, "windows": clipped}


def manifest_limit(conn, fields, role=None):
    depot, district = lots.text(fields, "depot"), lots.text(fields, "district")
    key = lots.text(fields, "lot")
    item = lots.lot(conn, key)
    if depot != item["depot"]:
        raise BusinessError("Manifest depot does not match the stored lot")
    at = lots.whole(fields, "now", 1)
    lane = route(conn, depot, district)
    if lane is None:
        return {"lot": key, "capacity": 0, "reason": "no_route", "revision": 0}
    details = match(conn, depot, district, at, lots.shape(item, 1))
    if details.reason:
        return {"lot": key, "capacity": 0, "reason": details.reason, "revision": lane["revision"]}
    limit = min(lane["capacity_kg"] // item["kg_per_unit"], item["units"])
    return {"lot": key, "capacity": limit, "total_kg": limit * item["kg_per_unit"],
            "revision": lane["revision"], "last_load_at": min(lane["active_to"], item["pickup_until"])}
