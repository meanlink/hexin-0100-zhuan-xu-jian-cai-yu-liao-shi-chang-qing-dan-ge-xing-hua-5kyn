CREATE TABLE IF NOT EXISTS approved_alternatives (
    family TEXT NOT NULL,
    origin_sku TEXT NOT NULL,
    substitute_sku TEXT NOT NULL,
    grade INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    approved INTEGER NOT NULL,
    PRIMARY KEY(family,origin_sku,substitute_sku),
    CHECK(origin_sku<>substitute_sku)
);
CREATE TABLE IF NOT EXISTS exploration_cap (
    subscriber TEXT NOT NULL,
    day_utc INTEGER NOT NULL,
    notice TEXT NOT NULL,
    PRIMARY KEY(subscriber,day_utc),
    UNIQUE(notice)
);
