-- Statement import: accounts, raw statement rows, staged review rows, batch lifecycle,
-- dedup keys and self-transfer aliases. Rebuilds import_batch and entry (SQLite ALTER procedure).

DROP VIEW v_monthly_totals;
DROP VIEW v_entry_realized;
DROP VIEW v_entry_active;

CREATE TABLE import_batch_new (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('history', 'statement')),
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('pending', 'active', 'undone', 'discarded')),
    created_at    TEXT NOT NULL,
    confirmed_at  TEXT,
    undone_at     TEXT,
    note          TEXT
);
INSERT INTO import_batch_new (id, kind, status, created_at, confirmed_at, undone_at, note)
    SELECT id, kind, status, created_at, created_at, undone_at, note FROM import_batch;
DROP TABLE import_batch;
ALTER TABLE import_batch_new RENAME TO import_batch;

CREATE TABLE account (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE CHECK (trim(name) <> ''),
    kind  TEXT NOT NULL CHECK (kind IN ('card', 'checking'))
);
INSERT INTO account (name, kind) VALUES ('Nubank Cartão', 'card'), ('Nubank Conta', 'checking');

-- Raw statement rows exactly as read. A file is stored once (by hash) even if re-uploaded.
CREATE TABLE raw_statement_row (
    id              INTEGER PRIMARY KEY,
    source_file_id  INTEGER NOT NULL REFERENCES source_file(id),
    row_number      INTEGER NOT NULL CHECK (row_number > 0),
    cells_json      TEXT NOT NULL CHECK (json_valid(cells_json)),
    UNIQUE (source_file_id, row_number)
);
CREATE TRIGGER raw_statement_row_no_update BEFORE UPDATE ON raw_statement_row
BEGIN SELECT RAISE(ABORT, 'raw_statement_row is immutable'); END;
CREATE TRIGGER raw_statement_row_no_delete BEFORE DELETE ON raw_statement_row
BEGIN SELECT RAISE(ABORT, 'raw_statement_row is immutable'); END;

CREATE TABLE entry_new (
    id                    INTEGER PRIMARY KEY,
    batch_id              INTEGER NOT NULL REFERENCES import_batch(id),
    raw_sheet_row_id      INTEGER UNIQUE REFERENCES raw_sheet_row(id),
    raw_statement_row_id  INTEGER UNIQUE REFERENCES raw_statement_row(id),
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
    CHECK ((raw_sheet_row_id IS NULL) <> (raw_statement_row_id IS NULL)),
    CHECK (raw_statement_row_id IS NULL OR (dedup_key IS NOT NULL AND account_id IS NOT NULL)),
    CHECK (kind = 'transfer' OR (kind = 'income') = (amount_milli > 0)),
    CHECK (installment_number IS NULL OR installment_number <= installment_total)
);
INSERT INTO entry_new (id, batch_id, raw_sheet_row_id, date, item, category, description, motive,
        payment_method, kind, installment_number, installment_total, amount_milli, status,
        created_at, updated_at, deleted_at)
    SELECT id, batch_id, raw_sheet_row_id, date, item, category, description, motive,
        payment_method, kind, installment_number, installment_total, amount_milli, status,
        created_at, updated_at, deleted_at
    FROM entry;
DROP TABLE entry;
ALTER TABLE entry_new RENAME TO entry;
CREATE INDEX entry_date_idx ON entry(date);
CREATE INDEX entry_category_idx ON entry(category);
CREATE INDEX entry_batch_idx ON entry(batch_id);

-- Statement lines recognised as already present in the history (not re-inserted).
CREATE TABLE statement_match (
    dedup_key  TEXT NOT NULL,
    entry_id   INTEGER NOT NULL REFERENCES entry(id),
    batch_id   INTEGER NOT NULL REFERENCES import_batch(id),
    PRIMARY KEY (dedup_key, entry_id)
);

-- Rows of an import under review (one per raw statement line). Kept as an audit trail.
CREATE TABLE staged_row (
    id                    INTEGER PRIMARY KEY,
    batch_id              INTEGER NOT NULL REFERENCES import_batch(id),
    raw_statement_row_id  INTEGER NOT NULL REFERENCES raw_statement_row(id),
    position              INTEGER NOT NULL,
    grp                   TEXT NOT NULL CHECK (grp IN ('new', 'existing', 'transfer', 'ignored')),
    action                TEXT NOT NULL CHECK (action IN ('import', 'skip')),
    account_id            INTEGER NOT NULL REFERENCES account(id),
    dedup_key             TEXT NOT NULL,
    rule_key              TEXT NOT NULL,
    source_text           TEXT NOT NULL,
    date                  TEXT NOT NULL,
    item                  TEXT,
    category              TEXT,
    description           TEXT,
    motive                TEXT,
    payment_method        TEXT,
    kind                  TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer')),
    installment_number    INTEGER,
    installment_total     INTEGER,
    amount_milli          INTEGER NOT NULL,
    confidence            TEXT NOT NULL CHECK (confidence IN ('rule', 'suggestion', 'review')),
    notes_json            TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(notes_json)),
    match_entry_ids_json  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(match_entry_ids_json)),
    entry_id              INTEGER REFERENCES entry(id),
    UNIQUE (batch_id, raw_statement_row_id)
);

-- Names that identify the user in statements (Pix to/from myself). Private, editable.
CREATE TABLE self_alias (
    name  TEXT PRIMARY KEY CHECK (trim(name) <> '')
);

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
