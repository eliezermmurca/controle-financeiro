-- Manual entries typed on screen: own raw table (the form as submitted, immutable) and a
-- 'manual' batch kind. Rebuilds import_batch and entry (SQLite ALTER procedure).

DROP VIEW v_cashflow;
DROP VIEW v_monthly_totals;
DROP VIEW v_entry_realized;
DROP VIEW v_entry_active;

CREATE TABLE import_batch_new (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('history', 'statement', 'manual')),
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('pending', 'active', 'undone', 'discarded')),
    created_at    TEXT NOT NULL,
    confirmed_at  TEXT,
    undone_at     TEXT,
    note          TEXT
);
INSERT INTO import_batch_new SELECT id, kind, status, created_at, confirmed_at, undone_at, note
    FROM import_batch;
DROP TABLE import_batch;
ALTER TABLE import_batch_new RENAME TO import_batch;

CREATE TABLE raw_manual_row (
    id          INTEGER PRIMARY KEY,
    batch_id    INTEGER NOT NULL REFERENCES import_batch(id),
    cells_json  TEXT NOT NULL CHECK (json_valid(cells_json)),
    created_at  TEXT NOT NULL
);
CREATE TRIGGER raw_manual_row_no_update BEFORE UPDATE ON raw_manual_row
BEGIN SELECT RAISE(ABORT, 'raw_manual_row is immutable'); END;
CREATE TRIGGER raw_manual_row_no_delete BEFORE DELETE ON raw_manual_row
BEGIN SELECT RAISE(ABORT, 'raw_manual_row is immutable'); END;

CREATE TABLE entry_new (
    id                    INTEGER PRIMARY KEY,
    batch_id              INTEGER NOT NULL REFERENCES import_batch(id),
    raw_sheet_row_id      INTEGER UNIQUE REFERENCES raw_sheet_row(id),
    raw_statement_row_id  INTEGER UNIQUE REFERENCES raw_statement_row(id),
    raw_manual_row_id     INTEGER UNIQUE REFERENCES raw_manual_row(id),
    account_id            INTEGER REFERENCES account(id),
    dedup_key             TEXT UNIQUE,
    source_text           TEXT,
    date                  TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    item                  TEXT NOT NULL CHECK (trim(item) <> ''),
    category              TEXT REFERENCES category(name) ON UPDATE CASCADE,
    description           TEXT,
    motive                TEXT REFERENCES motive(name) ON UPDATE CASCADE,
    payment_method        TEXT REFERENCES payment_method(name) ON UPDATE CASCADE,
    kind                  TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer')),
    installment_number    INTEGER CHECK (installment_number >= 1),
    installment_total     INTEGER CHECK (installment_total >= 1),
    amount_milli          INTEGER NOT NULL,
    status                TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'excluded')),
    created_at            TEXT NOT NULL,
    updated_at            TEXT,
    deleted_at            TEXT,
    asset_id              INTEGER REFERENCES asset(id),
    CHECK ((raw_sheet_row_id IS NOT NULL) + (raw_statement_row_id IS NOT NULL)
           + (raw_manual_row_id IS NOT NULL) = 1),
    CHECK (raw_statement_row_id IS NULL OR (dedup_key IS NOT NULL AND account_id IS NOT NULL)),
    CHECK (kind = 'transfer' OR (kind = 'income') = (amount_milli > 0)),
    CHECK (installment_number IS NULL OR installment_number <= installment_total)
);
INSERT INTO entry_new (id, batch_id, raw_sheet_row_id, raw_statement_row_id, account_id,
        dedup_key, source_text, date, item, category, description, motive, payment_method,
        kind, installment_number, installment_total, amount_milli, status, created_at,
        updated_at, deleted_at, asset_id)
    SELECT id, batch_id, raw_sheet_row_id, raw_statement_row_id, account_id, dedup_key,
        source_text, date, item, category, description, motive, payment_method, kind,
        installment_number, installment_total, amount_milli, status, created_at, updated_at,
        deleted_at, asset_id
    FROM entry;
DROP TABLE entry;
ALTER TABLE entry_new RENAME TO entry;
CREATE INDEX entry_date_idx ON entry(date);
CREATE INDEX entry_category_idx ON entry(category);
CREATE INDEX entry_batch_idx ON entry(batch_id);
CREATE INDEX entry_asset_idx ON entry(asset_id);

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

CREATE VIEW v_cashflow AS
    SELECT * FROM v_entry_realized WHERE kind IN ('income', 'expense');
