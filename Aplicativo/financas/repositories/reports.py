"""Read-only report queries."""

import json
import sqlite3

from financas.services.reconciliation import Totals


def history_batch_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        "SELECT f.batch_id FROM source_file f JOIN import_batch b ON b.id = f.batch_id "
        "WHERE f.format = 'master_sheet' AND b.status = 'active' ORDER BY f.id DESC LIMIT 1"
    ).fetchone()
    return row["batch_id"] if row else None


def history_sha256(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT f.sha256 FROM source_file f JOIN import_batch b ON b.id = f.batch_id "
        "WHERE f.format = 'master_sheet' AND b.status = 'active' ORDER BY f.id DESC LIMIT 1"
    ).fetchone()
    return row["sha256"] if row else None


def raw_history_rows(conn: sqlite3.Connection, batch_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT r.row_number, r.cells_json FROM raw_sheet_row r
           JOIN source_file f ON f.id = r.source_file_id
           WHERE f.batch_id = ? ORDER BY r.row_number""",
        (batch_id,),
    )
    return [{"row_number": r["row_number"], "cells": json.loads(r["cells_json"])} for r in rows]


def entry_monthly_totals(conn: sqlite3.Connection, batch_id: int) -> Totals:
    """All non-deleted entries of a batch, any status, by calendar month."""
    rows = conn.execute(
        """SELECT substr(date, 1, 7) AS month,
                  SUM(CASE WHEN kind = 'income'  THEN amount_milli ELSE 0 END) AS income,
                  SUM(CASE WHEN kind = 'expense' THEN amount_milli ELSE 0 END) AS expense
           FROM entry WHERE batch_id = ? AND deleted_at IS NULL
           GROUP BY month""",
        (batch_id,),
    )
    return {r["month"]: (r["income"], r["expense"]) for r in rows}


def entry_totals_between(conn: sqlite3.Connection, start: str, end: str) -> tuple[int, int]:
    row = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN kind = 'income'  THEN amount_milli END), 0),
                  COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_milli END), 0)
           FROM v_entry_active WHERE date BETWEEN ? AND ?""",
        (start, end),
    ).fetchone()
    return row[0], row[1]


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "raw_rows": one("SELECT count(*) FROM raw_sheet_row"),
        "entries": one("SELECT count(*) FROM v_entry_active"),
        "open_alerts": one("SELECT count(*) FROM review_alert WHERE status = 'open'"),
        "rules": one("SELECT count(*) FROM rule"),
        "budget": one("SELECT count(*) FROM budget"),
    }


def open_alerts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT a.id, a.kind, a.group_key, a.detail, a.entry_id, r.row_number,
                  e.date, e.item, e.amount_milli, e.status AS entry_status
           FROM review_alert a
           LEFT JOIN raw_sheet_row r ON r.id = a.raw_sheet_row_id
           LEFT JOIN entry e ON e.id = a.entry_id
           WHERE a.status = 'open'
           ORDER BY a.kind, a.group_key, r.row_number, a.id"""
    ).fetchall()


def future_entries(conn: sqlite3.Connection, today: str) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT e.id, e.date, e.item, e.description, e.amount_milli, r.row_number
           FROM v_entry_active e LEFT JOIN raw_sheet_row r ON r.id = e.raw_sheet_row_id
           WHERE e.date > ? ORDER BY e.date""",
        (today,),
    ).fetchall()
