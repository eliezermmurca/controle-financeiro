-- User-defined goals (objetivos): target amount and date, progress from manual savings
-- or from a linked asset's latest balance.

CREATE TABLE goal (
    id                   INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL CHECK (trim(name) <> ''),
    icon                 TEXT NOT NULL DEFAULT '🎯',
    target_milli         INTEGER NOT NULL CHECK (target_milli > 0),
    target_date          TEXT CHECK (target_date IS NULL OR target_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    saved_milli          INTEGER NOT NULL DEFAULT 0 CHECK (saved_milli >= 0),
    asset_id             INTEGER REFERENCES asset(id),
    monthly_plan_milli   INTEGER NOT NULL DEFAULT 0 CHECK (monthly_plan_milli >= 0),
    notes                TEXT,
    done_at              TEXT,
    created_at           TEXT NOT NULL
);
