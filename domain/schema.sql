CREATE TABLE IF NOT EXISTS material_lots (
    lot TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    sku TEXT NOT NULL,
    depot TEXT NOT NULL,
    width_mm INTEGER NOT NULL,
    length_mm INTEGER NOT NULL,
    kg_per_unit INTEGER NOT NULL CHECK(kg_per_unit > 0),
    listed_at INTEGER NOT NULL,
    pickup_until INTEGER NOT NULL,
    units INTEGER NOT NULL CHECK(units >= 0),
    revision INTEGER NOT NULL CHECK(revision > 0),
    state TEXT NOT NULL CHECK(state IN ('available','recheck','removed'))
);
CREATE INDEX IF NOT EXISTS available_lot_family ON material_lots(family,sku,state,pickup_until);
CREATE TABLE IF NOT EXISTS inspection_slips (
    lot TEXT NOT NULL REFERENCES material_lots(lot),
    revision INTEGER NOT NULL,
    inspected INTEGER NOT NULL,
    defect TEXT NOT NULL,
    units INTEGER NOT NULL CHECK(units >= 0),
    PRIMARY KEY(lot,revision)
);
