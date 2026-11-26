"""Builds a database with fictitious data for screenshots and demos (no real data).

Usage: python -m financas.demo  → creates data/demo/financas_demo.db and serves it on :8001
"""

import sys
from datetime import date
from pathlib import Path

from financas.config import APP_DIR, Paths
from financas.db import connect, migrate
from financas.services import example_data

DEMO_DIR = APP_DIR / "data" / "demo"


def build(db_path: Path, today: date) -> Paths:
    """Fresh demo database file (used by `python -m financas.demo` and the README screenshots)."""
    if db_path.exists():
        db_path.unlink()
    paths = Paths(db_path, db_path.parent / "backups", Path("x"), Path("x"))
    conn = connect(db_path)
    migrate(conn, paths.backups)
    example_data.populate(conn, paths.backups, today)
    conn.close()
    return paths


def main() -> int:
    from waitress import serve

    from financas.web import create_app

    paths = build(DEMO_DIR / "financas_demo.db", date.today())
    print("Demonstração com dados fictícios em http://127.0.0.1:8001")
    serve(create_app(paths), host="127.0.0.1", port=8001, threads=4)
    return 0


if __name__ == "__main__":
    sys.exit(main())
