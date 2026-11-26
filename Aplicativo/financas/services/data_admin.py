"""Whole-database administration: counts, load the example data, erase everything."""

import sqlite3
from datetime import date
from pathlib import Path

from financas.db import backup, migrate
from financas.services import example_data

COUNTED = {
    "entries": "SELECT count(*) FROM entry WHERE deleted_at IS NULL",
    "assets": "SELECT count(*) FROM asset",
    "goals": "SELECT count(*) FROM goal",
    "imports": "SELECT count(*) FROM import_batch WHERE kind = 'statement'",
    "rules": "SELECT count(*) FROM rule",
}
CONFIRM_WORD = "APAGAR"


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {key: conn.execute(sql).fetchone()[0] for key, sql in COUNTED.items()}


def is_empty(conn: sqlite3.Connection) -> bool:
    """No entries, assets, goals or batches: safe to load the example data."""
    tables = ("entry", "asset", "goal", "import_batch")
    return not any(conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in tables)


def load_example(conn: sqlite3.Connection, backups_dir: Path, today: date) -> None:
    if not is_empty(conn):
        raise ValueError("O banco já tem dados. Apague tudo antes de carregar o exemplo.")
    example_data.populate(conn, backups_dir, today)


def erase_all(conn: sqlite3.Connection, backups_dir: Path, confirmation: str) -> Path:
    """Back up, then drop every table, view and trigger and recreate the empty schema.

    Raw layers are immutable row by row (triggers block DELETE), so a full reset rebuilds
    the database instead of deleting rows. The backup is kept in `backups_dir`.
    """
    if confirmation.strip() != CONFIRM_WORD:
        raise ValueError(f"Digite {CONFIRM_WORD} para confirmar.")
    saved = backup(conn, backups_dir, "antes_de_apagar_tudo")
    objects = conn.execute(
        "SELECT type, name FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' AND type IN ('view', 'trigger', 'table') "
        "ORDER BY CASE type WHEN 'view' THEN 0 WHEN 'trigger' THEN 1 ELSE 2 END"
    ).fetchall()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for kind, name in objects:
                conn.execute(f'DROP {kind.upper()} IF EXISTS "{name}"')
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("VACUUM")
    migrate(conn, backups_dir)
    return saved
