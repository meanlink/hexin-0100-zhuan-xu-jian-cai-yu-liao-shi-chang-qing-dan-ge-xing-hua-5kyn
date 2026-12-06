"""Stock recorded in indivisible packs, with independent condition revisions."""
from dataclasses import dataclass
from unicodedata import normalize

from runtime.errors import BusinessError


@dataclass(frozen=True)
class LoadShape:
    width: int
    length: int
    pieces: int
    kg: int


def text(fields, name, limit=100):
    raw = fields.get(name)
    if not isinstance(raw, str):
        raise BusinessError(f"{name} needs text", 400)
    value = normalize("NFKC", raw).strip()
    if not value or len(value) > limit or any(ord(ch) < 32 for ch in value):
        raise BusinessError(f"{name} exceeds the text policy", 400)
    return value


def whole(fields, name, low=0, high=4_102_444_800):
    value = fields.get(name)
    if type(value) is not int or not low <= value <= high:
        raise BusinessError(f"{name} must be an integer from {low} to {high}", 400)
    return value


def measure(fields, field):
    value = whole(fields, field, 1, 20000)
    factor = {"mm": 1, "cm": 10}.get(fields.get("unit"))
    if factor is None or value * factor > 12000:
        raise BusinessError("Variable length units are limited to mm and cm", 400)
    return value * factor


def lot(conn, key):
    row = conn.execute("SELECT * FROM material_lots WHERE lot=?", (key,)).fetchone()
    if row is None:
        raise BusinessError("Unknown material lot", 404)
    return row


def register(conn, fields, role=None):
    key, family, sku, depot = (text(fields, name) for name in ("lot", "family", "sku", "depot"))
    birth, end = whole(fields, "listed_at", 1), whole(fields, "pickup_until", 1)
    if birth >= end or end - birth > 30*86400:
        raise BusinessError("Lot must fit a valid thirty-day collection term", 400)
    width, length = measure(fields, "width"), measure(fields, "length")
    items, weight = whole(fields, "units", 1, 2000), whole(fields, "kg_per_unit", 1, 300)
    conn.execute("INSERT INTO material_lots VALUES(?,?,?,?,?,?,?,?,?,?,1,'available')",
                 (key, family, sku, depot, width, length, weight, birth, end, items))
    conn.execute("INSERT INTO inspection_slips VALUES(?,1,?,'initial',?)", (key, birth, items))
    return {"lot": key, "revision": 1, "units": items, "usable_until": end}


def inspect(conn, fields, role=None):
    key = text(fields, "lot")
    current = lot(conn, key)
    expected = whole(fields, "expected", 1)
    if expected != current["revision"] or current["state"] == "removed":
        raise BusinessError("Material condition changed or lot already removed")
    observed, remaining = whole(fields, "now", 1), whole(fields, "units", 0, 2000)
    cause = text(fields, "defect")
    previous = conn.execute("SELECT max(inspected) FROM inspection_slips WHERE lot=?", (key,)).fetchone()[0]
    if observed < previous or observed >= current["pickup_until"]:
        raise BusinessError("Inspection time is outside the current collection term")
    if cause not in {"dry", "cracked", "damp", "removed"}:
        raise BusinessError("Unknown material condition evidence", 400)
    if remaining > current["units"]:
        raise BusinessError("Inspection cannot restore sold or broken pieces")
    state = {"dry": "available", "cracked": "recheck", "damp": "recheck", "removed": "removed"}[cause]
    conn.execute("UPDATE material_lots SET state=?,units=?,revision=revision+1 WHERE lot=?",
                 (state, remaining, key))
    conn.execute("INSERT INTO inspection_slips VALUES(?,?,?,?,?)",
                 (key, expected+1, observed, cause, remaining))
    return {"lot": key, "revision": expected+1, "state": state, "units": remaining, "defect": cause}


def supply(conn, family, now):
    return conn.execute(
        "SELECT * FROM material_lots WHERE family=? AND state='available' AND units>0 "
        "AND listed_at<=? AND pickup_until>? ORDER BY lot", (family, now, now)
    ).fetchall()


def shape(row, pieces):
    return LoadShape(row["width_mm"], row["length_mm"], pieces, row["kg_per_unit"]*pieces)


def deduct(conn, row, pieces):
    updated = conn.execute(
        "UPDATE material_lots SET units=units-?,revision=revision+1 "
        "WHERE lot=? AND revision=? AND units>=? AND state='available'",
        (pieces, row["lot"], row["revision"], pieces)
    ).rowcount
    if updated != 1:
        raise BusinessError("Pack count changed before carrier confirmation")
    return row["revision"]+1


def depot_report(conn, fields, role=None):
    depot, now = text(fields, "depot"), whole(fields, "now", 1)
    rows = conn.execute(
        "SELECT l.lot,l.revision,l.state,l.units,l.pickup_until,i.defect FROM material_lots l "
        "LEFT JOIN inspection_slips i ON i.lot=l.lot AND i.revision=(SELECT max(revision) "
        "FROM inspection_slips WHERE lot=l.lot) WHERE l.depot=? ORDER BY l.lot", (depot,)
    )
    result = []
    for row in rows:
        state = "expired" if now >= row["pickup_until"] else row["state"]
        result.append({**dict(row), "collection_state": state, "ready_pieces": row["units"] if state=="available" else 0})
    return {"depot": depot, "as_of": now, "stock": result}


def lot_history(conn, fields, role=None):
    key = text(fields, "lot")
    current = lot(conn, key)
    condition = conn.execute(
        "SELECT revision,inspected,defect,units FROM inspection_slips WHERE lot=? ORDER BY revision",
        (key,)
    )
    return {"lot": key, "revision": current["revision"], "state": current["state"],
            "measurements": [current["width_mm"], current["length_mm"]],
            "inspections": [dict(row) for row in condition]}


def expiring(conn, fields, role=None):
    now = whole(fields, "now", 1)
    horizon = whole(fields, "within", 300, 172800)
    depot = text(fields, "depot")
    horizon_end = now + horizon
    rows = conn.execute(
        "SELECT lot,sku,units,state,pickup_until FROM material_lots WHERE depot=? "
        "AND pickup_until>? AND pickup_until<=? AND state<>'removed' AND units>0 "
        "ORDER BY pickup_until,lot", (depot, now, horizon_end)
    )
    return {"depot": depot, "opening": now, "cutoff": horizon_end, "lots": [dict(row) for row in rows]}
