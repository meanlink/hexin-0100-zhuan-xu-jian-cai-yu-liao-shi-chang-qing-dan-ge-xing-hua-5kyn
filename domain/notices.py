"""Persist buyer notifications and guard stock and policy at carrier pickup."""
from domain import lots, needs, ranking
from runtime.errors import BusinessError

TTL = 1800


def lookup(conn, key):
    row = conn.execute("SELECT * FROM notices WHERE notice=?", (key,)).fetchone()
    if row is None:
        raise BusinessError("Unknown pickup notice", 404)
    return row


def current_offer(conn, request, key, now):
    demand, excluded = needs.demand_context(conn, request, now)
    lot = lots.lot(conn, key)
    if lot["state"] != "available" or not lot["listed_at"] <= now < lot["pickup_until"]:
        raise BusinessError("Depot cannot release withdrawn, damaged or expired material", code="lot_unavailable")
    resolved, reason = ranking.suitability(conn, demand, excluded, lot, now)
    if reason:
        raise BusinessError(reason, code=reason)
    return demand, lot, resolved


def prepare(conn, fields, role=None):
    notice, request, key = (lots.text(fields, name) for name in ("notice", "request", "lot"))
    now = lots.whole(fields, "now", 1)
    demand, lot, result = current_offer(conn, request, key, now)
    stamp = lots.text(fields, "stamp", 64)
    if stamp != result["stamp"]:
        raise BusinessError("Recommendation stamp became stale")
    exists = conn.execute(
        "SELECT 1 FROM notices WHERE request=? AND lot=? AND state IN ('ready','sent') AND valid_until>?",
        (request, key, now)
    ).fetchone()
    if exists:
        raise BusinessError("An unexpired notice exists for this request and lot")
    if result["alternative"]:
        if not ranking.explore_available(conn, demand, now):
            raise BusinessError("Daily alternative notice already reserved")
        conn.execute("INSERT INTO exploration_cap VALUES(?,?,?)", (demand["subscriber"], now//86400, notice))
    until = min(result["pickup_until"], now + TTL)
    revisions = result["versions"]
    conn.execute("INSERT INTO notices VALUES(?,?,?,?,?,?,?,?,?,?,'ready')",
                 (notice, request, key, revisions["demand"], revisions["lot"], revisions["lane"],
                  revisions["alternative"], stamp, now, until))
    return {"notice": notice, "request": request, "state": "ready", "valid_until": until, "versions": revisions}


def check_live(conn, fields, states):
    key, now = lots.text(fields, "notice"), lots.whole(fields, "now", 1)
    notice = lookup(conn, key)
    if notice["state"] not in states or not notice["issued"] <= now < notice["valid_until"]:
        raise BusinessError("Pickup notice state is expired or already sealed")
    demand, lot, current = current_offer(conn, notice["request"], notice["lot"], now)
    if notice["stamp"] != current["stamp"]:
        raise BusinessError("Demand, transport or lot revision was superseded", code="stale_pick")
    return notice, demand, lot, now


def dispatch(conn, fields, role=None):
    notice, demand, lot, _ = check_live(conn, fields, {"ready","sent"})
    conn.execute("UPDATE notices SET state='sent' WHERE notice=?", (notice["notice"],))
    return {"notice": notice["notice"], "state": "sent", "depot": lot["depot"], "qty": demand["quantity"],
            "valid_until": notice["valid_until"], "lot": lot["lot"]}


def confirm(conn, fields, role=None):
    notice, demand, lot, now = check_live(conn, fields, {"sent"})
    carrier = lots.text(fields, "carrier")
    if lots.whole(fields, "pieces", 1, 60) != demand["quantity"]:
        raise BusinessError("Carrier count does not match issued demand")
    pieces = demand["quantity"]
    weight = pieces * lot["kg_per_unit"]
    revision = lots.deduct(conn, lot, pieces)
    conn.execute("INSERT INTO loads VALUES(?,?,?,?,?)", (notice["notice"], now, pieces, weight, carrier))
    conn.execute("UPDATE notices SET state='fulfilled' WHERE notice=?", (notice["notice"],))
    needs.record_pickup(conn, demand["subscriber"], lot["depot"], now)
    return {"notice": notice["notice"], "pieces": pieces, "remaining": lot["units"] - pieces,
            "lot_revision": revision, "state": "fulfilled", "kg": weight}


def cancel(conn, fields, role=None):
    notice = lookup(conn, lots.text(fields, "notice"))
    if notice["state"] == "fulfilled":
        raise BusinessError("Fulfilled load cannot cancel")
    conn.execute("UPDATE notices SET state='canceled' WHERE notice=?", (notice["notice"],))
    return {"notice": notice["notice"], "state": "canceled"}


def report(conn, fields, role=None):
    notice = lookup(conn, lots.text(fields, "notice"))
    load = conn.execute("SELECT confirmed,pieces,weight_kg,carrier FROM loads WHERE notice=?",
                        (notice["notice"],)).fetchone()
    now = lots.whole(fields, "now", 1)
    preview = dict(notice)
    if notice["state"] in {"ready", "sent"}:
        try:
            check_live(conn, fields, {"ready", "sent"})
        except BusinessError as error:
            preview["invalid_reason"] = error.code
    return {"notice": preview, "load": dict(load) if load else None, "as_of": now}


def expire(conn, fields, role=None):
    now = lots.whole(fields, "now", 1)
    limit = lots.whole(fields, "limit", 1, 500) if "limit" in fields else 100
    due = conn.execute(
        "SELECT notice,valid_until FROM notices WHERE state IN ('ready','sent') AND valid_until<=? "
        "ORDER BY valid_until,notice LIMIT ?", (now, limit)
    ).fetchall()
    events = []
    for row in due:
        conn.execute("UPDATE notices SET state='canceled' WHERE notice=?", (row["notice"],))
        conn.execute("INSERT INTO dispatch_expirations VALUES(?,?)", (row["notice"], row["valid_until"]))
        events.append(dict(row))
    return {"as_of": now, "expired": events}


def carrier_ledger(conn, fields, role=None):
    carrier = lots.text(fields, "carrier")
    since, until = lots.whole(fields, "start", 1), lots.whole(fields, "stop", 1)
    if since >= until or until - since > 31 * 86400:
        raise BusinessError("Carrier report must cover at most 31 days", 400)
    result = conn.execute(
        "SELECT l.notice,l.confirmed,l.pieces,l.weight_kg,n.lot,n.request "
        "FROM loads l JOIN notices n ON n.notice=l.notice "
        "WHERE l.carrier=? AND confirmed>=? AND confirmed<? ORDER BY l.confirmed,l.notice",
        (carrier, since, until)
    )
    rows = [dict(event) for event in result]
    return {"carrier": carrier, "loads": rows, "weight_kg": sum(item["weight_kg"] for item in rows)}
