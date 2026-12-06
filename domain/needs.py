"""Demand quantities, direct specifications and opt-out preferences."""
from domain import lots
from runtime.errors import BusinessError


def get(conn, key):
    need = conn.execute("SELECT * FROM demands WHERE request=?", (key,)).fetchone()
    if need is None:
        raise BusinessError("Unknown demand", 404)
    return need


def define(conn, fields, role=None):
    request, subscriber = lots.text(fields, "request"), lots.text(fields, "subscriber")
    family, preferred = lots.text(fields, "family"), lots.text(fields, "preferred")
    district = lots.text(fields, "district")
    width, length = lots.measure(fields, "width"), lots.measure(fields, "length")
    count = lots.whole(fields, "quantity", 1, 60)
    max_age = lots.whole(fields, "max_age", 3600, 30*86400)
    now, expires = lots.whole(fields, "now", 1), lots.whole(fields, "window_end", 1)
    if not now < expires <= now + max_age:
        raise BusinessError("Demand expires outside buyer collection policy", 400)
    expected = lots.whole(fields, "expected")
    row = conn.execute("SELECT * FROM demands WHERE request=?", (request,)).fetchone()
    if expected != (row["revision"] if row else 0) or (row and row["subscriber"] != subscriber):
        raise BusinessError("Demand owner or revision changed")
    flexible = fields.get("mixed_sizes")
    if type(flexible) is not bool:
        raise BusinessError("mixed_sizes must be specified", 400)
    blacklist = fields.get("exclude_depots", [])
    if not isinstance(blacklist, list) or len(blacklist) > 20:
        raise BusinessError("Up to twenty depot exclusions allowed", 400)
    blacklist = [lots.text({"depot": value}, "depot") for value in blacklist]
    if len(set(blacklist)) != len(blacklist):
        raise BusinessError("Duplicate depot exclusion", 400)
    conn.execute(
        "INSERT INTO demands VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0) ON CONFLICT(request) DO UPDATE SET "
        "family=excluded.family,preferred=excluded.preferred,district=excluded.district,"
        "width_mm=excluded.width_mm,length_mm=excluded.length_mm,quantity=excluded.quantity,"
        "max_age=excluded.max_age,window_end=excluded.window_end,mixed_sizes=excluded.mixed_sizes,"
        "revision=excluded.revision,stopped=0",
        (request, subscriber, family, preferred, district, width, length, count, max_age, expires,
         flexible, expected+1)
    )
    conn.execute("DELETE FROM exclusions WHERE request=?", (request,))
    conn.executemany("INSERT INTO exclusions VALUES(?,?)", [(request, depot) for depot in blacklist])
    return {"request": request, "revision": expected+1, "window_end": expires, "pieces": count}


def stop(conn, fields, role=None):
    key = lots.text(fields, "request")
    row = get(conn, key)
    if row["revision"] != lots.whole(fields, "expected", 1) or row["stopped"]:
        raise BusinessError("Demand already changed or stopped")
    conn.execute("UPDATE demands SET stopped=1,revision=revision+1 WHERE request=?", (key,))
    return {"request": key, "revision": row["revision"]+1, "stopped": True}


def rejected_by_need(demand, lot, at, omitted):
    if lot["depot"] in omitted:
        return "depot_optout"
    if lot["units"] < demand["quantity"]:
        return "insufficient_pack"
    if at - lot["listed_at"] > demand["max_age"]:
        return "lot_age"
    requested = sorted((demand["width_mm"], demand["length_mm"]))
    offered = sorted((lot["width_mm"], lot["length_mm"]))
    if requested == offered:
        return None
    if demand["mixed_sizes"] and all(want <= have * 1.05 and have <= want * 1.05
                                     for want, have in zip(requested, offered)):
        return None
    return "mismatched_dimensions"


def demand_context(conn, key, moment):
    data = get(conn, key)
    if data["stopped"] or moment >= data["window_end"]:
        raise BusinessError("Demand window is closed", code="demand_closed")
    omissions = {row[0] for row in conn.execute("SELECT depot FROM exclusions WHERE request=?", (key,))}
    return data, omissions


def preference(conn, subscriber, depot, now):
    row = conn.execute("SELECT pickups,latest FROM pickup_preferences WHERE subscriber=? AND depot=?",
                       (subscriber, depot)).fetchone()
    if not row or row["latest"] > now:
        return 0
    elapsed_weeks = (now - row["latest"]) // (86400*7)
    return max(0, min(row["pickups"], 10) - elapsed_weeks)


def record_pickup(conn, subscriber, depot, now):
    conn.execute(
        "INSERT INTO pickup_preferences VALUES(?,?,1,?) ON CONFLICT(subscriber,depot) DO UPDATE SET "
        "pickups=pickups+1,latest=max(latest,excluded.latest)", (subscriber, depot, now)
    )


def summary(conn, fields, role=None):
    key, now = lots.text(fields, "request"), lots.whole(fields, "now", 1)
    request = get(conn, key)
    rows = conn.execute("SELECT depot,pickups,latest FROM pickup_preferences WHERE subscriber=? ORDER BY depot",
                        (request["subscriber"],))
    return {"request": key, "revision": request["revision"], "stopped": bool(request["stopped"]),
            "active": not request["stopped"] and now < request["window_end"], "depot_preferences": [dict(row) for row in rows]}


def remove_preference(conn, fields, role=None):
    subscriber, depot = lots.text(fields, "subscriber"), lots.text(fields, "depot")
    request = get(conn, lots.text(fields, "request"))
    if request["subscriber"] != subscriber:
        raise BusinessError("Preference updates require the current subscriber")
    removed = conn.execute("DELETE FROM pickup_preferences WHERE subscriber=? AND depot=?", (subscriber, depot)).rowcount
    return {"subscriber": subscriber, "depot": depot, "removed": bool(removed)}


def due_demands(conn, fields, role=None):
    at = lots.whole(fields, "now", 1)
    horizon = lots.whole(fields, "within", 1, 86400)
    depot = lots.text(fields, "district")
    remaining = conn.execute(
        "SELECT request,family,quantity,revision,window_end FROM demands WHERE district=? "
        "AND stopped=0 AND window_end>? AND window_end<=? ORDER BY window_end,request",
        (depot, at, at+horizon)
    )
    return {"district": depot, "at": at, "due": [dict(row) for row in remaining]}
