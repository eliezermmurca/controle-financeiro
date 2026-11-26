"""SQL for the entries (lançamentos) page: filtered search, totals, edit and soft delete."""

import json
import sqlite3

from financas.services.entries import EntryFilter

_SELECT = """
SELECT e.*, s.row_number AS sheet_row, r.row_number AS file_row, f.file_name AS file_name
FROM v_entry_active e
LEFT JOIN raw_sheet_row s ON s.id = e.raw_sheet_row_id
LEFT JOIN raw_statement_row r ON r.id = e.raw_statement_row_id
LEFT JOIN source_file f ON f.id = r.source_file_id
"""


def _where(f: EntryFilter) -> tuple[str, list]:
    clauses, params = [], []
    if f.start:
        clauses.append("e.date >= ?")
        params.append(f.start)
    if f.end:
        clauses.append("e.date <= ?")
        params.append(f.end)
    for column, value in (
        ("category", f.category),
        ("motive", f.motive),
        ("payment_method", f.payment_method),
    ):
        if value == EntryFilter.NONE:
            clauses.append(f"e.{column} IS NULL")
        elif value:
            clauses.append(f"e.{column} = ?")
            params.append(value)
    if f.kind:
        clauses.append("e.kind = ?")
        params.append(f.kind)
    if f.status != "all":
        clauses.append("e.status = ?")
        params.append(f.status)
    if f.text:
        like = "%" + f.text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append(
            "(e.item LIKE ? ESCAPE '\\' OR e.description LIKE ? ESCAPE '\\' "
            "OR e.source_text LIKE ? ESCAPE '\\' OR e.category LIKE ? ESCAPE '\\')"
        )
        params += [like] * 4
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def search(
    conn: sqlite3.Connection, f: EntryFilter, limit: int | None = None, offset: int = 0
) -> list[sqlite3.Row]:
    where, params = _where(f)
    sql = _SELECT + where + " ORDER BY e.date DESC, e.id DESC"
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        params += [limit, offset]
    return conn.execute(sql, params).fetchall()


def summary(conn: sqlite3.Connection, f: EntryFilter) -> sqlite3.Row:
    where, params = _where(f)
    return conn.execute(
        f"""SELECT count(*) AS count,
               COALESCE(SUM(CASE WHEN e.kind = 'income' THEN e.amount_milli END), 0) AS income,
               COALESCE(SUM(CASE WHEN e.kind = 'expense' THEN e.amount_milli END), 0) AS expense,
               COALESCE(SUM(CASE WHEN e.kind = 'transfer' THEN e.amount_milli END), 0)
                   AS transfer
            FROM v_entry_active e {where}""",
        params,
    ).fetchone()


def get(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return conn.execute(_SELECT + " WHERE e.id = ?", (entry_id,)).fetchone()


def update(conn: sqlite3.Connection, entry_id: int, values: dict, now: str) -> None:
    columns = (
        "date", "item", "category", "description", "motive", "payment_method", "kind",
        "installment_number", "installment_total", "amount_milli", "status",
    )  # fmt: skip
    sets = ", ".join(f"{c} = ?" for c in columns)
    conn.execute(
        f"UPDATE entry SET {sets}, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
        (*(values[c] for c in columns), now, entry_id),
    )


def insert_manual(conn: sqlite3.Connection, form: dict[str, str], values: dict, now: str) -> int:
    """Manual entry: its own batch, the raw form as typed, then the treated entry."""
    batch = conn.execute(
        "INSERT INTO import_batch (kind, status, created_at, confirmed_at, note) "
        "VALUES ('manual', 'active', ?, ?, 'Lançamento manual')",
        (now, now),
    ).lastrowid
    raw = conn.execute(
        "INSERT INTO raw_manual_row (batch_id, cells_json, created_at) VALUES (?, ?, ?)",
        (batch, json.dumps(form, ensure_ascii=False), now),
    ).lastrowid
    columns = (
        "date", "item", "category", "description", "motive", "payment_method", "kind",
        "installment_number", "installment_total", "amount_milli", "status",
    )  # fmt: skip
    return conn.execute(
        f"INSERT INTO entry (batch_id, raw_manual_row_id, created_at, {', '.join(columns)}) "
        f"VALUES (?, ?, ?, {', '.join('?' for _ in columns)})",
        (batch, raw, now, *(values[c] for c in columns)),
    ).lastrowid


def soft_delete(conn: sqlite3.Connection, entry_id: int, now: str) -> int:
    return conn.execute(
        "UPDATE entry SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
        (now, now, entry_id),
    ).rowcount


def lookups(conn: sqlite3.Connection) -> dict[str, list[str]]:
    one = lambda sql: [r[0] for r in conn.execute(sql)]  # noqa: E731
    return {
        "categories": one("SELECT name FROM category ORDER BY name"),
        "motives": one("SELECT name FROM motive ORDER BY name"),
        "methods": one("SELECT name FROM payment_method ORDER BY name"),
        "items": one("SELECT DISTINCT item FROM v_entry_active ORDER BY item"),
    }
