-- Net worth: assets, balance snapshots, transfer → asset links.

CREATE TABLE asset (
    id                INTEGER PRIMARY KEY,
    name              TEXT NOT NULL UNIQUE CHECK (trim(name) <> ''),
    institution       TEXT NOT NULL,
    kind              TEXT NOT NULL
                      CHECK (kind IN ('cash', 'rdb', 'cdb', 'fund', 'lca', 'treasury', 'stock', 'crypto', 'other')),
    asset_class       TEXT NOT NULL
                      CHECK (asset_class IN ('Conta', 'Reserva', 'Renda fixa com prazo', 'Renda variável', 'Cripto')),
    is_reserve        INTEGER NOT NULL DEFAULT 0 CHECK (is_reserve IN (0, 1)),
    daily_liquidity   INTEGER NOT NULL DEFAULT 1 CHECK (daily_liquidity IN (0, 1)),
    maturity_date     TEXT CHECK (maturity_date IS NULL OR maturity_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    rate_note         TEXT,
    quantity          TEXT,
    cost_basis_milli  INTEGER CHECK (cost_basis_milli IS NULL OR cost_basis_milli >= 0),
    opened_on         TEXT,
    active            INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes             TEXT
);

CREATE TABLE asset_snapshot (
    id             INTEGER PRIMARY KEY,
    asset_id       INTEGER NOT NULL REFERENCES asset(id),
    date           TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    balance_milli  INTEGER NOT NULL CHECK (balance_milli >= 0),
    recorded_at    TEXT NOT NULL,
    UNIQUE (asset_id, date)
);

-- Transfer item names that always mean a given asset (learned when linking).
CREATE TABLE asset_alias (
    item      TEXT PRIMARY KEY CHECK (trim(item) <> ''),
    asset_id  INTEGER NOT NULL REFERENCES asset(id)
);

-- Only transfers are linked (enforced in the service); amount sign seen from the checking
-- account: negative = deposit into the asset, positive = withdrawal from it.
ALTER TABLE entry ADD COLUMN asset_id INTEGER REFERENCES asset(id);
CREATE INDEX entry_asset_idx ON entry(asset_id);
