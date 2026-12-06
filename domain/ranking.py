"""Recommend pickup lots with scoped alternative exploration and exact fit checks."""
from collections import Counter
from hashlib import sha256

from domain import lots, needs, transport
from runtime.errors import BusinessError


def approve(conn, fields, role=None):
    family, by_sku, alt = (lots.text(fields, name) for name in ("family", "origin_sku", "substitute_sku"))
    grade, expected = lots.whole(fields, "grade", 1, 4), lots.whole(fields, "expected")
    if by_sku == alt:
        raise BusinessError("Alternative must change SKU", 400)
    old = conn.execute(
         "SELECT revision FROM approved_alternatives WHERE family=? AND origin_sku=? AND substitute_sku=?",
         (family, by_sku, alt)
    ).fetchone()
    if expected != (old[0] if old else 0):
        raise BusinessError("Substitute rule revision changed")
    active = fields.get("approved")
    if type(active) is not bool:
        raise BusinessError("Approval must be boolean", 400)
    conn.execute(
        "INSERT INTO approved_alternatives VALUES(?,?,?,?,?,?) ON CONFLICT(family,origin_sku,substitute_sku) "
        "DO UPDATE SET grade=excluded.grade,revision=excluded.revision,approved=excluded.approved",
        (family, by_sku, alt, grade, expected+1, active)
    )
    return {"family": family, "origin_sku": by_sku, "substitute_sku": alt,
            "revision": expected+1, "approved": active}


def alternative(conn, request, sku):
    if sku == request["preferred"]:
        return 0, 100
    rule = conn.execute(
        "SELECT revision,grade FROM approved_alternatives WHERE family=? AND origin_sku=? "
        "AND substitute_sku=? AND approved=1", (request["family"], request["preferred"], sku)
    ).fetchone()
    return (rule["revision"], 50 + 5*rule["grade"]) if rule else None


def suitability(conn, data, omitted, row, now):
    if data["family"] != row["family"]:
        return None, "material_family"
    reason = needs.rejected_by_need(data, row, now, omitted)
    if reason:
        return None, reason
    choice = alternative(conn, data, row["sku"])
    if not choice:
        return None, "unapproved_sku"
    load = lots.shape(row, data["quantity"])
    lane = transport.match(conn, row["depot"], data["district"], now, load)
    if lane.reason:
        return None, lane.reason
    alt_version, fit = choice
    prior = needs.preference(conn, data["subscriber"], row["depot"], now)
    urgency = max(0, 16 - (row["pickup_until"] - now) // 3600)
    waste = min(10, max(0, row["units"] - data["quantity"]))
    rank = fit + prior * 2 + urgency - waste
    expires = min(row["pickup_until"], lane.lane["active_to"], data["window_end"])
    stamp = sha256(str((data["request"], row["lot"], data["revision"], row["revision"],
                         lane.lane["revision"], alt_version, expires)).encode()).hexdigest()
    return {"lot": row["lot"], "sku": row["sku"], "depot": row["depot"], "kg": load.kg,
            "score": rank, "pickup_until": expires, "alternative": bool(alt_version), "stamp": stamp,
            "versions": {"demand": data["revision"], "lot": row["revision"],
                         "lane": lane.lane["revision"], "alternative": alt_version}}, None


def explore_available(conn, request, moment):
    return conn.execute("SELECT 1 FROM exploration_cap WHERE subscriber=? AND day_utc=?",
                        (request["subscriber"], moment//86400)).fetchone() is None


def pick_diverse(candidates, explore):
    rows = sorted(candidates, key=lambda row: (-row["score"], row["pickup_until"], row["lot"]))
    chosen = []
    remaining = []
    sites = set()
    for row in rows:
        if row["depot"] in sites:
            remaining.append(row)
        else:
            chosen.append(row)
            sites.add(row["depot"])
    picks = (chosen + remaining)[:5]
    if explore and picks and all(not offer["alternative"] for offer in picks):
        preferred_depots = {offer["depot"] for offer in picks[:2]}
        contender = next(
            (offer for offer in rows if offer["alternative"] and offer["depot"] not in preferred_depots), None
        )
        if contender:
            picks = picks[:4] + [contender]
    return picks


def recommend(conn, fields, role=None):
    request = lots.text(fields, "request")
    now = lots.whole(fields, "now", 1)
    data, omitted = needs.demand_context(conn, request, now)
    reasons = Counter()
    offers = []
    for row in lots.supply(conn, data["family"], now):
        decision, detail = suitability(conn, data, omitted, row, now)
        if detail:
            reasons[detail] += 1
        else:
            offers.append(decision)
    allow_explore = explore_available(conn, data, now)
    picks = pick_diverse(offers, allow_explore)
    return {"request": request, "revision": data["revision"], "eligible": len(offers),
            "offers": picks, "filtered": dict(reasons), "exploration_remaining": allow_explore}


def compare(conn, fields, role=None):
    data, excluded = needs.demand_context(conn, lots.text(fields, "request"), lots.whole(fields, "now", 1))
    at = lots.whole(fields, "now", 1)
    codes = fields.get("lots")
    if not isinstance(codes, list) or not 1 <= len(codes) <= 10:
        raise BusinessError("Compare between one and ten material lots", 400)
    keys = [lots.text({"lot": value}, "lot") for value in codes]
    result = []
    for key in dict.fromkeys(keys):
        available = lots.lot(conn, key)
        if available["state"] != "available":
            reason, candidate = "unavailable_condition", None
        elif not available["listed_at"] <= at < available["pickup_until"]:
            reason, candidate = "outside_stock_window", None
        else:
            candidate, reason = suitability(conn, data, excluded, available, at)
        result.append({"lot": key, "failure": reason, "candidate": candidate})
    return {"request": data["request"], "as_of": at, "comparisons": result}
