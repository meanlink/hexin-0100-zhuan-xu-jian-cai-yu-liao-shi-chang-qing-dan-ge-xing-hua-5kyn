CREATE TABLE IF NOT EXISTS lanes (
    depot TEXT NOT NULL,
    district TEXT NOT NULL,
    revision INTEGER NOT NULL,
    guide TEXT NOT NULL,
    max_width INTEGER NOT NULL,
    max_length INTEGER NOT NULL,
    capacity_kg INTEGER NOT NULL,
    active_from INTEGER NOT NULL,
    active_to INTEGER NOT NULL,
    suspended INTEGER NOT NULL,
    PRIMARY KEY(depot,district)
);
CREATE TABLE IF NOT EXISTS lane_bulletins (
    depot TEXT NOT NULL,
    district TEXT NOT NULL,
    revision INTEGER NOT NULL,
    message TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY(depot,district,revision),
    FOREIGN KEY(depot,district) REFERENCES lanes(depot,district)
);
