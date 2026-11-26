-- User settings: name, goals and simulator assumptions (values are canonical text).

CREATE TABLE setting (
    key         TEXT PRIMARY KEY CHECK (trim(key) <> ''),
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- Budget limits may now be any non-positive amount for any category (unchanged), and
-- report queries read only realized income/expense (transfers excluded) from this view.
CREATE VIEW v_cashflow AS
    SELECT * FROM v_entry_realized WHERE kind IN ('income', 'expense');
