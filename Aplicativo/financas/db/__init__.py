"""SQLite access: connections, transactions, numbered migrations and backups."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
BACKUPS_KEPT = 30


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, autocommit=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block atomically: commit on success, roll back on any error."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def backup(conn: sqlite3.Connection, backups_dir: Path, reason: str) -> Path:
    """Copy the live database with the SQLite backup API and keep the newest 30."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    target = backups_dir / f"financas_{stamp}_{reason}.db"
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    for old in sorted(backups_dir.glob("financas_*.db"))[:-BACKUPS_KEPT]:
        old.unlink()
    return target


def pending_migrations(conn: sqlite3.Connection) -> list[Path]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migration "
        "(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migration")}
    files = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
    return [f for f in files if int(f.name[:3]) not in applied]


def migrate(conn: sqlite3.Connection, backups_dir: Path) -> list[str]:
    """Apply pending numbered migrations, each atomically. Backs up first if data exists.

    Foreign keys are switched off while migrating so tables can be rebuilt (SQLite's
    documented ALTER procedure); each migration must leave foreign_key_check clean.
    """
    pending = pending_migrations(conn)
    if pending and conn.execute("SELECT count(*) FROM schema_migration").fetchone()[0]:
        backup(conn, backups_dir, "schema")
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for path in pending:
            with transaction(conn):
                for statement in _split_sql(path.read_text(encoding="utf-8")):
                    conn.execute(statement)
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise sqlite3.IntegrityError(f"{path.name}: foreign key violations {broken}")
                conn.execute(
                    "INSERT INTO schema_migration (version, name, applied_at) VALUES (?, ?, ?)",
                    (int(path.name[:3]), path.name, datetime.now().isoformat(timespec="seconds")),
                )
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return [p.name for p in pending]


def _split_sql(script: str) -> list[str]:
    """Split a migration into complete statements (triggers contain inner semicolons)."""
    statements, buffer = [], ""
    for line in script.splitlines(keepends=True):
        if line.lstrip().startswith("--"):
            continue
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        raise ValueError("migration ends with an incomplete SQL statement")
    return statements
