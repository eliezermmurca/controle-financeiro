"""SQL for assets, balance snapshots, aliases and transfer links."""

import sqlite3
from collections import defaultdict
from datetime import date

from financas.services.yields import Flow, Snapshot

ASSET_COLUMNS = (
    "name", "institution", "kind", "asset_class", "is_reserve", "daily_liquidity",
    "maturity_date", "rate_note", "quantity", "cost_basis_milli", "opened_on", "active", "notes",
)  # fmt: skip


def list_assets(conn: sqlite3.Connection, active_only: bool = False) -> list[sqlite3.Row]:
    where = " WHERE active = 1" if active_only else ""
    return conn.execute(f"SELECT * FROM asset{where} ORDER BY asset_class, name").fetchall()


def get_asset(conn: sqlite3.Connection, asset_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM asset WHERE id = ?", (asset_id,)).fetchone()


def insert_asset(conn: sqlite3.Connection, values: dict) -> int:
    cols = ", ".join(ASSET_COLUMNS)
    marks = ", ".join("?" for _ in ASSET_COLUMNS)
    cur = conn.execute(
        f"INSERT INTO asset ({cols}) VALUES ({marks})", [values[c] for c in ASSET_COLUMNS]
    )
    return cur.lastrowid


def update_asset(conn: sqlite3.Connection, asset_id: int, values: dict) -> None:
    sets = ", ".join(f"{c} = ?" for c in ASSET_COLUMNS)
    conn.execute(
        f"UPDATE asset SET {sets} WHERE id = ?", [*(values[c] for c in ASSET_COLUMNS), asset_id]
    )


def count_assets(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM asset").fetchone()[0]


def upsert_snapshot(
    conn: sqlite3.Connection, asset_id: int, when: str, balance_milli: int, now: str
) -> None:
    conn.execute(
        """INSERT INTO asset_snapshot (asset_id, date, balance_milli, recorded_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT (asset_id, date) DO UPDATE SET balance_milli = excluded.balance_milli,
               recorded_at = excluded.recorded_at""",
        (asset_id, when, balance_milli, now),
    )


def snapshots(conn: sqlite3.Connection) -> dict[int, list[Snapshot]]:
    out: dict[int, list[Snapshot]] = defaultdict(list)
    for r in conn.execute("SELECT asset_id, date, balance_milli FROM asset_snapshot ORDER BY date"):
        out[r["asset_id"]].append(Snapshot(date.fromisoformat(r["date"]), r["balance_milli"]))
    return out


def flows(conn: sqlite3.Connection) -> dict[int, list[Flow]]:
    """Linked transfers seen from the asset: money leaving checking is a deposit."""
    out: dict[int, list[Flow]] = defaultdict(list)
    rows = conn.execute(
        """SELECT asset_id, date, amount_milli FROM v_entry_active
           WHERE kind = 'transfer' AND status = 'confirmed' AND asset_id IS NOT NULL"""
    )
    for r in rows:
        out[r["asset_id"]].append(Flow(date.fromisoformat(r["date"]), -r["amount_milli"]))
    return out


def add_alias(conn: sqlite3.Connection, item: str, asset_id: int) -> None:
    conn.execute(
        "INSERT INTO asset_alias (item, asset_id) VALUES (?, ?) "
        "ON CONFLICT (item) DO UPDATE SET asset_id = excluded.asset_id",
        (item.strip(), asset_id),
    )


def auto_link(conn: sqlite3.Connection) -> int:
    """Link unlinked transfers whose item is an alias or exactly an asset name."""
    return conn.execute(
        """UPDATE entry SET asset_id = COALESCE(
               (SELECT asset_id FROM asset_alias WHERE item = entry.item),
               (SELECT id FROM asset WHERE name = entry.item))
           WHERE kind = 'transfer' AND asset_id IS NULL AND deleted_at IS NULL
             AND (item IN (SELECT item FROM asset_alias) OR item IN (SELECT name FROM asset))"""
    ).rowcount


def unlinked_transfers(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT id, date, item, description, amount_milli, source_text FROM v_entry_active
           WHERE kind = 'transfer' AND asset_id IS NULL ORDER BY date DESC, id DESC"""
    ).fetchall()


def linked_transfers(conn: sqlite3.Connection, asset_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT id, date, item, amount_milli, source_text FROM v_entry_active
           WHERE kind = 'transfer' AND asset_id = ? ORDER BY date DESC, id DESC""",
        (asset_id,),
    ).fetchall()


def link_entry(conn: sqlite3.Connection, entry_id: int, asset_id: int | None) -> int:
    return conn.execute(
        "UPDATE entry SET asset_id = ? WHERE id = ? AND kind = 'transfer' AND deleted_at IS NULL",
        (asset_id, entry_id),
    ).rowcount
