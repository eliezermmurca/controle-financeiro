-- Physical goods (vehicles, real estate, other) as assets of class 'Bens', their link to
-- the FIPE price table and a local cache of FIPE lookups. Rebuilds asset (new CHECKs).

CREATE TABLE asset_new (
    id                INTEGER PRIMARY KEY,
    name              TEXT NOT NULL UNIQUE CHECK (trim(name) <> ''),
    institution       TEXT NOT NULL,
    kind              TEXT NOT NULL
                      CHECK (kind IN ('cash', 'rdb', 'cdb', 'fund', 'lca', 'treasury', 'stock',
                                      'crypto', 'other', 'vehicle', 'real_estate', 'good')),
    asset_class       TEXT NOT NULL
                      CHECK (asset_class IN ('Conta', 'Reserva', 'Renda fixa com prazo',
                                             'Renda variável', 'Cripto', 'Bens')),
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
INSERT INTO asset_new SELECT * FROM asset;
DROP TABLE asset;
ALTER TABLE asset_new RENAME TO asset;

-- Which FIPE entry values a vehicle (codes as used by the public FIPE API).
CREATE TABLE asset_fipe (
    asset_id       INTEGER PRIMARY KEY REFERENCES asset(id),
    vehicle_type   TEXT NOT NULL CHECK (vehicle_type IN ('carros', 'motos', 'caminhoes')),
    brand_code     TEXT NOT NULL,
    model_code     TEXT NOT NULL,
    year_code      TEXT NOT NULL,
    label          TEXT,
    fipe_code      TEXT,
    reference      TEXT,
    last_value_milli INTEGER,
    fetched_at     TEXT
);

CREATE TABLE fipe_cache (
    path        TEXT PRIMARY KEY,
    body        TEXT NOT NULL CHECK (json_valid(body)),
    fetched_at  TEXT NOT NULL
);
