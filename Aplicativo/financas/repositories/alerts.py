"""SQL for resolving data-quality alerts."""

import json
import sqlite3


def get(conn: sqlite3.Connection, alert_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT a.*, r.cells_json FROM review_alert a
           LEFT JOIN raw_sheet_row r ON r.id = a.raw_sheet_row_id WHERE a.id = ?""",
        (alert_id,),
    ).fetchone()


def close(conn: sqlite3.Connection, alert_ids: list[int], status: str, now: str) -> int:
    marks = ",".join("?" for _ in alert_ids)
    return conn.execute(
        f"UPDATE review_alert SET status = ?, resolved_at = ? "
        f"WHERE status = 'open' AND id IN ({marks})",
        (status, now, *alert_ids),
    ).rowcount


def open_ids(conn: sqlite3.Connection, kind: str, group_key: str | None = None) -> list[int]:
    if group_key is None:
        rows = conn.execute(
            "SELECT id FROM review_alert WHERE status = 'open' AND kind = ?", (kind,)
        )
    else:
        rows = conn.execute(
            "SELECT id FROM review_alert WHERE status = 'open' AND kind = ? AND group_key = ?",
            (kind, group_key),
        )
    return [r[0] for r in rows]


def group_entries(conn: sqlite3.Connection, group_key: str) -> list[int]:
    rows = conn.execute(
        """SELECT a.entry_id FROM review_alert a JOIN entry e ON e.id = a.entry_id
           WHERE a.kind = 'exact_duplicate' AND a.group_key = ? AND a.status = 'open'
             AND e.deleted_at IS NULL
           ORDER BY e.id""",
        (group_key,),
    )
    return [r[0] for r in rows]


def exclude_entries(conn: sqlite3.Connection, entry_ids: list[int], now: str) -> None:
    conn.executemany(
        "UPDATE entry SET status = 'excluded', updated_at = ? WHERE id = ?",
        [(now, e) for e in entry_ids],
    )


def set_entry_field(conn: sqlite3.Connection, entry_id: int, column: str, value, now: str) -> None:
    if column not in {"category", "motive", "description", "payment_method"}:
        raise ValueError(column)
    conn.execute(
        f"UPDATE entry SET {column} = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
        (value, now, entry_id),
    )


def set_installment(conn: sqlite3.Connection, entry_id: int, number: int, total: int, now: str):
    conn.execute(
        "UPDATE entry SET installment_number = ?, installment_total = ?, updated_at = ? "
        "WHERE id = ?",
        (number, total, now, entry_id),
    )


def raw_cells(row: sqlite3.Row) -> dict:
    return json.loads(row["cells_json"]) if row["cells_json"] else {}
