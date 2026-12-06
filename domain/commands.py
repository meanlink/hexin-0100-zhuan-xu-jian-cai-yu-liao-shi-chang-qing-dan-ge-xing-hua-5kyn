"""Operational role map for the depot dispatch desk."""
from time import time

from domain import lots, needs, notices, ranking, transport

ALL = ("admin", "operator", "viewer")
STAFF = ("admin", "operator")
ADMIN = ("admin",)
OPERATIONS = {
    "register-stock-lot": (lots.register, STAFF),
    "inspect-stock-lot": (lots.inspect, STAFF),
    "lot-history": (lots.lot_history, STAFF),
    "expiring-lots": (lots.expiring, STAFF),
    "depot-stock": (lots.depot_report, ALL),
    "publish-carrier-lane": (transport.set_lane, ADMIN),
    "suspend-carrier-lane": (transport.suspend, STAFF),
    "carrier-lane": (transport.state, ALL),
    "manifest-limit": (transport.manifest_limit, STAFF),
    "pickup-windows": (transport.pickup_windows, ALL),
    "save-material-demand": (needs.define, STAFF),
    "stop-material-demand": (needs.stop, STAFF),
    "forget-depot-preference": (needs.remove_preference, STAFF),
    "due-demands": (needs.due_demands, STAFF),
    "demand-profile": (needs.summary, STAFF),
    "approve-substitution": (ranking.approve, ADMIN),
    "compare-lots": (ranking.compare, STAFF),
    "recommend-material-lots": (ranking.recommend, ALL),
    "prepare-pickup-notice": (notices.prepare, STAFF),
    "send-pickup-notice": (notices.dispatch, STAFF),
    "confirm-pickup-load": (notices.confirm, STAFF),
    "cancel-pickup-notice": (notices.cancel, STAFF),
    "expire-pickup-notices": (notices.expire, STAFF),
    "carrier-ledger": (notices.carrier_ledger, STAFF),
    "pickup-notice-status": (notices.report, STAFF),
}
NO_REPLAY = {"depot-stock", "carrier-lane", "pickup-windows", "demand-profile",
             "recommend-material-lots", "send-pickup-notice", "pickup-notice-status",
             "manifest-limit", "expiring-lots", "lot-history", "due-demands", "compare-lots", "carrier-ledger"}


def worker_once(conn):
    return notices.expire(conn, {"now": int(time()), "limit": 100})
