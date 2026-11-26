-- Market data cache (Banco Central SGS). Values are kept as the exact decimal text received.

CREATE TABLE market_value (
    series  INTEGER NOT NULL,
    date    TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    value   TEXT NOT NULL,
    PRIMARY KEY (series, date)
);

CREATE TABLE market_fetch (
    id          INTEGER PRIMARY KEY,
    series      INTEGER NOT NULL,
    fetched_at  TEXT NOT NULL,
    ok          INTEGER NOT NULL CHECK (ok IN (0, 1)),
    added       INTEGER NOT NULL DEFAULT 0,
    message     TEXT
);
