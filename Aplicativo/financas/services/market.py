"""Market benchmarks from the Banco Central SGS API, cached locally (the app works offline).

Series (verified 2026-11-25): 12 = CDI daily % per business day, 11 = Selic daily %,
433 = IPCA monthly %. Every request carries dataInicial/dataFinal; daily series are
requested in windows of at most 10 years.
"""

import json
import sqlite3
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from financas.db import transaction

SERIES = {12: "CDI", 433: "IPCA", 11: "Selic"}
DAILY = {12, 11}
FIRST_DATE = date(2023, 1, 1)
WINDOW_DAYS = 3650  # under the API's 10-year limit for daily series
TIMEOUT_SECONDS = 10
REFRESH_EVERY_DAYS = 7
URL = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
    "?formato=json&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}"
)

Fetcher = Callable[[str], bytes | None]  # returns None when the range has no data


def http_fetch(url: str) -> bytes | None:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # SGS answers 404 when the range has no values yet
            return None
        raise


def windows(code: int, start: date, end: date) -> list[tuple[date, date]]:
    if code not in DAILY:
        return [(start, end)]
    out, cursor = [], start
    while cursor <= end:
        stop = min(cursor + timedelta(days=WINDOW_DAYS - 1), end)
        out.append((cursor, stop))
        cursor = stop + timedelta(days=1)
    return out


def parse(payload: bytes) -> list[tuple[str, str]]:
    """SGS JSON → [(ISO date, decimal text)]. Raises ValueError on anything unexpected."""
    try:
        rows = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("resposta não é JSON") from exc
    if not isinstance(rows, list):
        raise ValueError("resposta inesperada")
    out = []
    for row in rows:
        try:
            day = datetime.strptime(row["data"], "%d/%m/%Y").date().isoformat()
            value = Decimal(row["valor"])
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError(f"linha inválida: {row!r}") from exc
        if not value.is_finite():
            raise ValueError(f"valor inválido: {row!r}")
        out.append((day, str(value)))
    return out


@dataclass(frozen=True)
class RefreshResult:
    name: str
    added: int
    error: str | None


def last_date(conn: sqlite3.Connection, code: int) -> date | None:
    row = conn.execute("SELECT max(date) FROM market_value WHERE series = ?", (code,)).fetchone()
    return date.fromisoformat(row[0]) if row[0] else None


def refresh(
    conn: sqlite3.Connection, today: date, fetch: Fetcher = http_fetch
) -> list[RefreshResult]:
    """Fetch only what is missing from the cache. Network errors are recorded, never raised."""
    results = []
    for code, name in SERIES.items():
        last = last_date(conn, code)
        start = last + timedelta(days=1) if last else FIRST_DATE
        added, error = 0, None
        try:
            rows = []
            if start <= today:
                for a, b in windows(code, start, today):
                    payload = fetch(URL.format(code=code, start=a, end=b))
                    if payload is not None:
                        rows += parse(payload)
            with transaction(conn):
                for day, value in rows:
                    added += conn.execute(
                        "INSERT OR IGNORE INTO market_value (series, date, value) VALUES (?, ?, ?)",
                        (code, day, value),
                    ).rowcount
        except (OSError, ValueError) as exc:  # URLError, timeouts and bad payloads
            error = f"{name}: {exc}"
        conn.execute(
            "INSERT INTO market_fetch (series, fetched_at, ok, added, message) "
            "VALUES (?, ?, ?, ?, ?)",
            (code, datetime.now().isoformat(timespec="seconds"), int(error is None), added, error),
        )
        results.append(RefreshResult(name, added, error))
    return results


def needs_refresh(conn: sqlite3.Connection, today: date) -> bool:
    row = conn.execute("SELECT max(fetched_at) FROM market_fetch WHERE ok = 1").fetchone()
    if not row[0]:
        return True
    return (today - date.fromisoformat(row[0][:10])).days >= REFRESH_EVERY_DAYS


def status(conn: sqlite3.Connection) -> dict:
    last_ok = conn.execute("SELECT max(fetched_at) FROM market_fetch WHERE ok = 1").fetchone()[0]
    last_error = conn.execute(
        "SELECT fetched_at, message FROM market_fetch WHERE ok = 0 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    latest = {
        SERIES[code]: (last_date(conn, code), _value(conn, code, last_date(conn, code)))
        for code in SERIES
    }
    return {"last_ok": last_ok, "last_error": last_error, "latest": latest}


def _value(conn, code: int, day: date | None) -> Decimal | None:
    if day is None:
        return None
    row = conn.execute(
        "SELECT value FROM market_value WHERE series = ? AND date = ?", (code, day.isoformat())
    ).fetchone()
    return Decimal(row[0]) if row else None


# ------------------------------------------------------------------ benchmarks
def cdi_return(conn: sqlite3.Connection, start: date, end: date) -> Decimal | None:
    """Accumulated CDI over (start, end]; None if the cache does not cover the interval."""
    last = last_date(conn, 12)
    if last is None or last < end - timedelta(days=5) or start < FIRST_DATE:
        return None
    rows = conn.execute(
        "SELECT value FROM market_value WHERE series = 12 AND date > ? AND date <= ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    factor = Decimal(1)
    for (value,) in rows:
        factor *= 1 + Decimal(value) / 100
    return factor - 1


def _month_end(first: date) -> date:
    return (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def ipca_return(conn: sqlite3.Connection, start: date, end: date) -> Decimal | None:
    """Accumulated IPCA of the calendar months lying entirely inside (start, end]."""
    rows = conn.execute(
        "SELECT date, value FROM market_value WHERE series = 433 AND date > ? AND date <= ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    full = [Decimal(v) for d, v in rows if _month_end(date.fromisoformat(d)) <= end]
    if not full:
        return None
    factor = Decimal(1)
    for value in full:
        factor *= 1 + value / 100
    return factor - 1
