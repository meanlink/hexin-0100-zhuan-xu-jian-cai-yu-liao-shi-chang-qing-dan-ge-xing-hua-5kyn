CREATE TABLE IF NOT EXISTS notices (
    notice TEXT PRIMARY KEY,
    request TEXT NOT NULL REFERENCES demands(request),
    lot TEXT NOT NULL REFERENCES material_lots(lot),
    request_revision INTEGER NOT NULL,
    lot_revision INTEGER NOT NULL,
    lane_revision INTEGER NOT NULL,
    alternative_revision INTEGER NOT NULL,
    stamp TEXT NOT NULL,
    issued INTEGER NOT NULL,
    valid_until INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('ready','sent','fulfilled','canceled'))
);
CREATE INDEX IF NOT EXISTS notice_scope ON notices(request,lot,state);
CREATE TABLE IF NOT EXISTS loads (
    notice TEXT PRIMARY KEY REFERENCES notices(notice),
    confirmed INTEGER NOT NULL,
    pieces INTEGER NOT NULL CHECK(pieces > 0),
    weight_kg INTEGER NOT NULL CHECK(weight_kg > 0),
    carrier TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dispatch_expirations (
    notice TEXT PRIMARY KEY REFERENCES notices(notice),
    expired_at INTEGER NOT NULL
);
