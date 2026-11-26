-- Initial schema: control, raw, lookup, treated and report layers.
-- Money columns end in _milli (integer milli-reais). Dates are ISO 8601 text.

CREATE TABLE import_batch (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('history', 'statement')),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'undone')),
    created_at  TEXT NOT NULL,
    undone_at   TEXT,
    note        TEXT
);

CREATE TABLE source_file (
    id          INTEGER PRIMARY KEY,
    batch_id    INTEGER NOT NULL REFERENCES import_batch(id),
    file_name   TEXT NOT NULL,
    sha256      TEXT NOT NULL CHECK (length(sha256) = 64),
    format      TEXT NOT NULL,
    row_count   INTEGER NOT NULL CHECK (row_count >= 0),
    UNIQUE (sha256, format)
);

-- Raw layer: spreadsheet rows exactly as read (cells as typed JSON). Immutable.
CREATE TABLE raw_sheet_row (
    id              INTEGER PRIMARY KEY,
    source_file_id  INTEGER NOT NULL REFERENCES source_file(id),
    sheet           TEXT NOT NULL,
    row_number      INTEGER NOT NULL CHECK (row_number > 0),
    cells_json      TEXT NOT NULL CHECK (json_valid(cells_json)),
    UNIQUE (source_file_id, sheet, row_number)
);

CREATE TRIGGER raw_sheet_row_no_update BEFORE UPDATE ON raw_sheet_row
BEGIN SELECT RAISE(ABORT, 'raw_sheet_row is immutable'); END;
CREATE TRIGGER raw_sheet_row_no_delete BEFORE DELETE ON raw_sheet_row
BEGIN SELECT RAISE(ABORT, 'raw_sheet_row is immutable'); END;

-- Editable lookup lists. Renaming cascades to entries, rules and budget.
CREATE TABLE category       (name TEXT PRIMARY KEY CHECK (trim(name) <> ''));
CREATE TABLE motive         (name TEXT PRIMARY KEY CHECK (trim(name) <> ''));
CREATE TABLE payment_method (name TEXT PRIMARY KEY CHECK (trim(name) <> ''));

-- Normalization of name variants, applied only in the treated layer.
CREATE TABLE value_mapping (
    field         TEXT NOT NULL CHECK (field IN ('category', 'motive', 'payment_method')),
    source_value  TEXT NOT NULL,
    target_value  TEXT NOT NULL,
    PRIMARY KEY (field, source_value)
);

INSERT INTO value_mapping (field, source_value, target_value) VALUES
    ('payment_method', 'Pix', 'PIX'),
    ('payment_method', 'Tranferência', 'Transferência'),
    ('category', 'Vestuario', 'Vestuário'),
    ('category', 'Higiênie', 'Higiene');

-- Treated layer.
CREATE TABLE entry (
    id                  INTEGER PRIMARY KEY,
    batch_id            INTEGER NOT NULL REFERENCES import_batch(id),
    raw_sheet_row_id    INTEGER UNIQUE REFERENCES raw_sheet_row(id),
    date                TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    item                TEXT NOT NULL,
    category            TEXT REFERENCES category(name) ON UPDATE CASCADE,
    description         TEXT,
    motive              TEXT REFERENCES motive(name) ON UPDATE CASCADE,
    payment_method      TEXT REFERENCES payment_method(name) ON UPDATE CASCADE,
    kind                TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer')),
    installment_number  INTEGER CHECK (installment_number >= 1),
    installment_total   INTEGER CHECK (installment_total >= 1),
    amount_milli        INTEGER NOT NULL,
    status              TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'excluded')),
    created_at          TEXT NOT NULL,
    updated_at          TEXT,
    deleted_at          TEXT,
    CHECK (raw_sheet_row_id IS NOT NULL),
    CHECK (kind = 'transfer' OR (kind = 'income') = (amount_milli > 0)),
    CHECK (installment_number IS NULL OR installment_number <= installment_total)
);

CREATE INDEX entry_date_idx ON entry(date);
CREATE INDEX entry_category_idx ON entry(category);

CREATE TABLE review_alert (
    id                INTEGER PRIMARY KEY,
    batch_id          INTEGER NOT NULL REFERENCES import_batch(id),
    kind              TEXT NOT NULL,
    entry_id          INTEGER REFERENCES entry(id),
    raw_sheet_row_id  INTEGER REFERENCES raw_sheet_row(id),
    group_key         TEXT,
    detail            TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    created_at        TEXT NOT NULL,
    resolved_at       TEXT
);

CREATE INDEX review_alert_kind_idx ON review_alert(kind, status);

-- Categorization rules (seeded from the legacy CSV, learned on review).
CREATE TABLE rule (
    key             TEXT PRIMARY KEY CHECK (trim(key) <> ''),
    item            TEXT NOT NULL,
    category        TEXT REFERENCES category(name) ON UPDATE CASCADE,
    description     TEXT,
    motive          TEXT REFERENCES motive(name) ON UPDATE CASCADE,
    payment_method  TEXT REFERENCES payment_method(name) ON UPDATE CASCADE,
    origin          TEXT NOT NULL CHECK (origin IN ('legacy_csv', 'learned', 'manual')),
    created_at      TEXT NOT NULL,
    updated_at      TEXT
);

CREATE TABLE budget (
    category      TEXT PRIMARY KEY REFERENCES category(name) ON UPDATE CASCADE,
    limit_milli   INTEGER NOT NULL CHECK (limit_milli <= 0),
    updated_at    TEXT NOT NULL
);

-- Report layer.
CREATE VIEW v_entry_active AS
    SELECT * FROM entry WHERE deleted_at IS NULL;

CREATE VIEW v_entry_realized AS
    SELECT * FROM entry
    WHERE deleted_at IS NULL AND status = 'confirmed' AND date <= date('now', 'localtime');

CREATE VIEW v_monthly_totals AS
    SELECT substr(date, 1, 7) AS month,
           SUM(CASE WHEN kind = 'income'  THEN amount_milli ELSE 0 END) AS income_milli,
           SUM(CASE WHEN kind = 'expense' THEN amount_milli ELSE 0 END) AS expense_milli
    FROM v_entry_realized
    GROUP BY month;
