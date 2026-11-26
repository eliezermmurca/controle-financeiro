"""Editing and soft-deleting treated entries (the raw layer is never touched)."""

import sqlite3
from datetime import datetime

from financas.db import transaction
from financas.repositories import entries as repo
from financas.repositories import ingest
from financas.services.entries import validate_edit


def save_edit(
    conn: sqlite3.Connection, entry_id: int, form: dict[str, str], now: datetime
) -> list[str]:
    """Validate and store an edit. Returns error messages (nothing is saved if any)."""
    if repo.get(conn, entry_id) is None:
        return ["lançamento não encontrado"]
    values, errors = validate_edit(form)
    if errors:
        return errors
    with transaction(conn):
        for table in ("category", "motive", "payment_method"):
            ingest.ensure_lookups(conn, table, [values[table]])
        repo.update(conn, entry_id, values, now.isoformat(timespec="seconds"))
    return []


def create_manual(
    conn: sqlite3.Connection, form: dict[str, str], now: datetime
) -> tuple[int | None, list[str]]:
    """Add an entry typed on screen. The submitted form is kept in raw_manual_row."""
    values, errors = validate_edit(form)
    if errors:
        return None, errors
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        for table in ("category", "motive", "payment_method"):
            ingest.ensure_lookups(conn, table, [values[table]])
        entry_id = repo.insert_manual(conn, form, values, stamp)
    return entry_id, []


def delete(conn: sqlite3.Connection, entry_id: int, now: datetime) -> bool:
    with transaction(conn):
        return repo.soft_delete(conn, entry_id, now.isoformat(timespec="seconds")) == 1
