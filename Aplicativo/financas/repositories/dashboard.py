"""Report queries behind the dashboard, budget and goals pages.

All of them read `v_cashflow`: confirmed, non-deleted, already-happened income and expense
entries. Transfers between own accounts never appear here.
"""

import sqlite3
from collections import Counter, defaultdict
from datetime import date

from financas.services.recurring import MonthCharges

NO_CATEGORY = "Sem categoria"
WEEKDAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]


def totals(conn: sqlite3.Connection, start: date, end: date) -> tuple[int, int]:
    """(income, expense) between two dates, inclusive."""
    row = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_milli END), 0),
                  COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_milli END), 0)
           FROM v_cashflow WHERE date BETWEEN ? AND ?""",
        (start.isoformat(), end.isoformat()),
    ).fetchone()
    return row[0], row[1]


def expense_by(
    conn: sqlite3.Connection, column: str, start: date, end: date, limit: int | None = None
):
    """Spending grouped by category, motive or item, largest first."""
    if column not in ("category", "motive", "item"):
        raise ValueError(column)
    sql = f"""SELECT COALESCE({column}, ?) AS name, SUM(amount_milli) AS total
              FROM v_cashflow WHERE kind = 'expense' AND date BETWEEN ? AND ?
              GROUP BY name ORDER BY total"""
    params: list = [
        NO_CATEGORY if column == "category" else "Sem motivo",
        start.isoformat(),
        end.isoformat(),
    ]
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return [(r["name"], r["total"]) for r in conn.execute(sql, params)]


def expense_by_weekday(conn: sqlite3.Connection, start: date, end: date) -> list[tuple[str, int]]:
    rows = dict(
        conn.execute(
            """SELECT CAST(strftime('%w', date) AS INTEGER), SUM(amount_milli) FROM v_cashflow
               WHERE kind = 'expense' AND date BETWEEN ? AND ? GROUP BY 1""",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
    )
    return [(WEEKDAYS[i], rows.get(i, 0)) for i in range(7)]


def daily_expense(conn: sqlite3.Connection, start: date, end: date) -> dict[str, int]:
    return dict(
        conn.execute(
            """SELECT date, SUM(amount_milli) FROM v_cashflow
               WHERE kind = 'expense' AND date BETWEEN ? AND ? GROUP BY date""",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
    )


def item_month_charges(conn: sqlite3.Connection, start: date, end: date):
    """(item · description, month) → MonthCharges, for recurring-charge detection."""
    rows = conn.execute(
        """SELECT item, COALESCE(description, '') AS description, substr(date, 1, 7) AS month,
                  amount_milli
           FROM v_cashflow WHERE kind = 'expense' AND date BETWEEN ? AND ?""",
        (start.isoformat(), end.isoformat()),
    )
    grouped: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in rows:
        label = f"{r['item']} · {r['description']}" if r["description"] else r["item"]
        grouped[(label, r["month"])].append(r["amount_milli"])
    return {
        key: MonthCharges(len(values), sum(values), max(Counter(values).values()))
        for key, values in grouped.items()
    }


def category_by_month(conn: sqlite3.Connection, start: date, end: date):
    rows = conn.execute(
        """SELECT COALESCE(category, ?) AS category, substr(date, 1, 7) AS month,
                  SUM(amount_milli) AS total
           FROM v_cashflow WHERE kind = 'expense' AND date BETWEEN ? AND ?
           GROUP BY category, month""",
        (NO_CATEGORY, start.isoformat(), end.isoformat()),
    )
    return {(r["category"], r["month"]): r["total"] for r in rows}


def salary_dates(conn: sqlite3.Connection) -> list[date]:
    rows = conn.execute(
        "SELECT DISTINCT date FROM v_cashflow "
        "WHERE kind = 'income' AND description = 'Salário Completo'"
    )
    return [date.fromisoformat(r[0]) for r in rows]


def budget(conn: sqlite3.Connection) -> dict[str, int]:
    return dict(
        conn.execute("SELECT category, limit_milli FROM budget ORDER BY category").fetchall()
    )


def save_budget(conn: sqlite3.Connection, limits: dict[str, int | None], now: str) -> None:
    for category, limit in limits.items():
        if limit is None:
            conn.execute("DELETE FROM budget WHERE category = ?", (category,))
        else:
            conn.execute(
                "INSERT INTO budget (category, limit_milli, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT (category) DO UPDATE SET limit_milli = excluded.limit_milli, "
                "updated_at = excluded.updated_at",
                (category, limit, now),
            )


def categories(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM category ORDER BY name")]


def pending_counts(conn: sqlite3.Connection) -> dict[str, int]:
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "alerts": one("SELECT count(*) FROM review_alert WHERE status = 'open'"),
        "imports": one("SELECT count(*) FROM import_batch WHERE status = 'pending'"),
        "unlinked": one(
            "SELECT count(*) FROM v_entry_active WHERE kind = 'transfer' AND asset_id IS NULL"
        ),
    }
