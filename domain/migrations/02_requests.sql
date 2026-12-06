CREATE TABLE IF NOT EXISTS demands (
    request TEXT PRIMARY KEY,
    subscriber TEXT NOT NULL,
    family TEXT NOT NULL,
    preferred TEXT NOT NULL,
    district TEXT NOT NULL,
    width_mm INTEGER NOT NULL,
    length_mm INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    max_age INTEGER NOT NULL,
    window_end INTEGER NOT NULL,
    mixed_sizes INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    stopped INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS exclusions (
    request TEXT NOT NULL REFERENCES demands(request),
    depot TEXT NOT NULL,
    PRIMARY KEY(request,depot)
);
CREATE TABLE IF NOT EXISTS pickup_preferences (
    subscriber TEXT NOT NULL,
    depot TEXT NOT NULL,
    pickups INTEGER NOT NULL,
    latest INTEGER NOT NULL,
    PRIMARY KEY(subscriber,depot)
);
