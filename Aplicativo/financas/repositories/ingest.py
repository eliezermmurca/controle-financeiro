"""SQL writes for batches, source files, raw rows, lookups, entries, alerts, rules and budget."""

import json
import sqlite3
from collections.abc import Iterable

from financas.services.history import EntryDraft, Mappings


def create_batch(conn: sqlite3.Connection, kind: str, now: str, note: str) -> int:
    cur = conn.execute(
        "INSERT INTO import_batch (kind, created_at, note) VALUES (?, ?, ?)", (kind, now, note)
    )
    return cur.lastrowid


def find_source_file(conn: sqlite3.Connection, fmt: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT f.* FROM source_file f JOIN import_batch b ON b.id = f.batch_id "
        "WHERE f.format = ? AND b.status = 'active' ORDER BY f.id DESC LIMIT 1",
        (fmt,),
    ).fetchone()


def create_source_file(
    conn: sqlite3.Connection, batch_id: int, name: str, sha256: str, fmt: str, rows: int
) -> int:
    cur = conn.execute(
        "INSERT INTO source_file (batch_id, file_name, sha256, format, row_count) "
        "VALUES (?, ?, ?, ?, ?)",
        (batch_id, name, sha256, fmt, rows),
    )
    return cur.lastrowid


def insert_raw_sheet_row(
    conn: sqlite3.Connection, source_file_id: int, sheet: str, row_number: int, cells: dict
) -> int:
    cur = conn.execute(
        "INSERT INTO raw_sheet_row (source_file_id, sheet, row_number, cells_json) "
        "VALUES (?, ?, ?, ?)",
        (source_file_id, sheet, row_number, json.dumps(cells, ensure_ascii=False)),
    )
    return cur.lastrowid


def load_mappings(conn: sqlite3.Connection) -> Mappings:
    rows = conn.execute("SELECT field, source_value, target_value FROM value_mapping")
    return {(r["field"], r["source_value"]): r["target_value"] for r in rows}


def ensure_lookups(conn: sqlite3.Connection, table: str, names: Iterable[str | None]) -> None:
    if table not in {"category", "motive", "payment_method"}:
        raise ValueError(f"unknown lookup table {table}")
    conn.executemany(
        f"INSERT OR IGNORE INTO {table} (name) VALUES (?)",
        [(n,) for n in set(names) if n is not None],
    )


def insert_entry(
    conn: sqlite3.Connection, batch_id: int, raw_id: int, e: EntryDraft, now: str
) -> int:
    cur = conn.execute(
        """INSERT INTO entry (batch_id, raw_sheet_row_id, date, item, category, description,
               motive, payment_method, kind, installment_number, installment_total,
               amount_milli, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            batch_id, raw_id, e.date, e.item, e.category, e.description, e.motive,
            e.payment_method, e.kind, e.installment_number, e.installment_total,
            e.amount_milli, now,
        ),
    )  # fmt: skip
    return cur.lastrowid


def insert_alert(
    conn: sqlite3.Connection,
    batch_id: int,
    kind: str,
    detail: str,
    now: str,
    entry_id: int | None = None,
    raw_id: int | None = None,
    group_key: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO review_alert (batch_id, kind, entry_id, raw_sheet_row_id, group_key,
               detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (batch_id, kind, entry_id, raw_id, group_key, detail, now),
    )


def insert_rule_if_missing(conn: sqlite3.Connection, rule: dict, now: str) -> bool:
    cur = conn.execute(
        """INSERT OR IGNORE INTO rule (key, item, category, description, motive,
               payment_method, origin, created_at)
           VALUES (:key, :item, :category, :description, :motive, :payment_method,
               'legacy_csv', :now)""",
        {**rule, "now": now},
    )
    return cur.rowcount == 1


def seed_budget_if_empty(conn: sqlite3.Connection, limits: list[tuple[str, int]], now: str) -> int:
    if conn.execute("SELECT count(*) FROM budget").fetchone()[0]:
        return 0
    ensure_lookups(conn, "category", (name for name, _ in limits))
    conn.executemany(
        "INSERT INTO budget (category, limit_milli, updated_at) VALUES (?, ?, ?)",
        [(name, limit, now) for name, limit in limits],
    )
    return len(limits)
