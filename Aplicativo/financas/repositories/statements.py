"""SQL for statement imports: raw rows, staged review rows, entries, matches, rules, batches."""

import json
import sqlite3
from datetime import date

from financas.parsers.statement import StatementLine
from financas.services.classify import KnownEntry, Rule, Staged, normalize_key

STAGED_FIELDS = (
    "action", "date", "item", "category", "description", "motive", "payment_method", "kind",
    "installment_number", "installment_total", "amount_milli",
)  # fmt: skip


def source_file_id(
    conn: sqlite3.Connection, batch_id: int, name: str, sha: str, fmt: str, rows: int
) -> tuple[int, bool]:
    """Return (id, created). A file already stored (same hash) is reused, not stored twice."""
    row = conn.execute(
        "SELECT id FROM source_file WHERE sha256 = ? AND format = ?", (sha, fmt)
    ).fetchone()
    if row:
        return row["id"], False
    cur = conn.execute(
        "INSERT INTO source_file (batch_id, file_name, sha256, format, row_count) "
        "VALUES (?, ?, ?, ?, ?)",
        (batch_id, name, sha, fmt, rows),
    )
    return cur.lastrowid, True


def raw_row_ids(
    conn: sqlite3.Connection, file_id: int, lines: list[StatementLine], created: bool
) -> dict[int, int]:
    if created:
        conn.executemany(
            "INSERT INTO raw_statement_row (source_file_id, row_number, cells_json) "
            "VALUES (?, ?, ?)",
            [(file_id, ln.row_number, json.dumps(ln.cells, ensure_ascii=False)) for ln in lines],
        )
    rows = conn.execute(
        "SELECT id, row_number FROM raw_statement_row WHERE source_file_id = ?", (file_id,)
    )
    return {r["row_number"]: r["id"] for r in rows}


def account_ids(conn: sqlite3.Connection) -> dict[str, int]:
    return {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM account")}


def accounts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT name, kind FROM account ORDER BY name").fetchall()


def account_kind(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT kind FROM account WHERE name = ?", (name,)).fetchone()
    return row["kind"] if row else None


def ensure_account(conn: sqlite3.Connection, name: str, kind: str) -> None:
    conn.execute("INSERT OR IGNORE INTO account (name, kind) VALUES (?, ?)", (name, kind))


def self_aliases(conn: sqlite3.Connection) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM self_alias ORDER BY name")]


def add_self_alias(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO self_alias (name) VALUES (?)", (name.strip(),))


def remove_self_alias(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("DELETE FROM self_alias WHERE name = ?", (name,))


def normalized_aliases(conn: sqlite3.Connection) -> set[str]:
    return {normalize_key(n) for n in self_aliases(conn)}


def known_keys(conn: sqlite3.Connection) -> dict[str, str]:
    """Dedup keys already in the treated layer (imported entries and history matches)."""
    rows = conn.execute(
        """SELECT dedup_key, batch_id FROM entry WHERE dedup_key IS NOT NULL
           UNION ALL
           SELECT m.dedup_key, m.batch_id FROM statement_match m"""
    )
    return {r["dedup_key"]: f"lote {r['batch_id']}" for r in rows}


def _known_entry(r: sqlite3.Row) -> KnownEntry:
    label = f"linha {r['row_number']} da planilha" if r["row_number"] else f"lançamento {r['id']}"
    return KnownEntry(
        r["id"], label, date.fromisoformat(r["date"]), r["item"], r["category"],
        r["description"], r["motive"], r["payment_method"], r["installment_number"],
        r["installment_total"], r["amount_milli"],
    )  # fmt: skip


_ENTRY_SQL = """SELECT e.*, s.row_number FROM v_entry_active e
                LEFT JOIN raw_sheet_row s ON s.id = e.raw_sheet_row_id"""


def all_entries(conn: sqlite3.Connection) -> list[KnownEntry]:
    return [_known_entry(r) for r in conn.execute(_ENTRY_SQL)]


def matchable_history(conn: sqlite3.Connection) -> list[KnownEntry]:
    """Spreadsheet entries not yet claimed by a statement line."""
    rows = conn.execute(
        _ENTRY_SQL + " WHERE e.raw_sheet_row_id IS NOT NULL "
        "AND e.id NOT IN (SELECT entry_id FROM statement_match)"
    )
    return [_known_entry(r) for r in rows]


def rules(conn: sqlite3.Connection) -> dict[str, Rule]:
    return {
        r["key"]: Rule(r["item"], r["category"], r["description"], r["motive"], r["payment_method"])
        for r in conn.execute("SELECT * FROM rule")
    }


def insert_staged(
    conn: sqlite3.Connection, batch_id: int, raw_id: int, position: int, s: Staged, account: int
) -> None:
    conn.execute(
        """INSERT INTO staged_row (batch_id, raw_statement_row_id, position, grp, action,
               account_id, dedup_key, rule_key, source_text, date, item, category, description,
               motive, payment_method, kind, installment_number, installment_total,
               amount_milli, confidence, notes_json, match_entry_ids_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            batch_id, raw_id, position, s.grp, s.action, account, s.dedup_key, s.rule_key,
            s.line.text, s.date, s.item, s.category, s.description, s.motive, s.payment_method,
            s.kind, s.installment_number, s.installment_total, s.amount_milli, s.confidence,
            json.dumps(s.notes, ensure_ascii=False), json.dumps(s.match_entry_ids),
        ),
    )  # fmt: skip


def staged_rows(conn: sqlite3.Connection, batch_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT st.*, f.file_name, r.row_number AS file_row
           FROM staged_row st
           JOIN raw_statement_row r ON r.id = st.raw_statement_row_id
           JOIN source_file f ON f.id = r.source_file_id
           WHERE st.batch_id = ? ORDER BY st.position""",
        (batch_id,),
    ).fetchall()


def update_staged(conn: sqlite3.Connection, staged_id: int, values: dict) -> None:
    sets = ", ".join(f"{k} = ?" for k in STAGED_FIELDS)
    conn.execute(
        f"UPDATE staged_row SET {sets} WHERE id = ?",
        (*(values[k] for k in STAGED_FIELDS), staged_id),
    )


def insert_statement_entry(
    conn: sqlite3.Connection, batch_id: int, st: sqlite3.Row, now: str
) -> int:
    cur = conn.execute(
        """INSERT INTO entry (batch_id, raw_statement_row_id, account_id, dedup_key, source_text,
               date, item, category, description, motive, payment_method, kind,
               installment_number, installment_total, amount_milli, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            batch_id, st["raw_statement_row_id"], st["account_id"], st["dedup_key"],
            st["source_text"], st["date"], st["item"], st["category"], st["description"],
            st["motive"], st["payment_method"], st["kind"], st["installment_number"],
            st["installment_total"], st["amount_milli"], now,
        ),
    )  # fmt: skip
    conn.execute("UPDATE staged_row SET entry_id = ? WHERE id = ?", (cur.lastrowid, st["id"]))
    return cur.lastrowid


def insert_match(conn: sqlite3.Connection, key: str, entry_ids: list[int], batch_id: int) -> None:
    conn.executemany(
        "INSERT OR IGNORE INTO statement_match (dedup_key, entry_id, batch_id) VALUES (?, ?, ?)",
        [(key, e, batch_id) for e in entry_ids],
    )


def upsert_learned_rule(conn: sqlite3.Connection, key: str, fields: dict, now: str) -> None:
    conn.execute(
        """INSERT INTO rule (key, item, category, description, motive, payment_method,
               origin, created_at)
           VALUES (:key, :item, :category, :description, :motive, :payment_method,
               'learned', :now)
           ON CONFLICT (key) DO UPDATE SET item = excluded.item, category = excluded.category,
               description = excluded.description, motive = excluded.motive,
               payment_method = excluded.payment_method, origin = 'learned', updated_at = :now""",
        {"key": key, "now": now, **fields},
    )


def entry_fields(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM entry WHERE id = ?", (entry_id,)).fetchone()


def insert_rule_if_missing(conn: sqlite3.Connection, key: str, fields: dict, now: str) -> None:
    conn.execute(
        """INSERT OR IGNORE INTO rule (key, item, category, description, motive,
               payment_method, origin, created_at)
           VALUES (:key, :item, :category, :description, :motive, :payment_method,
               'learned', :now)""",
        {"key": key, "now": now, **fields},
    )


def batch(conn: sqlite3.Connection, batch_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM import_batch WHERE id = ?", (batch_id,)).fetchone()


def set_batch_status(conn: sqlite3.Connection, batch_id: int, status: str, now: str) -> None:
    column = {"active": "confirmed_at", "undone": "undone_at"}.get(status)
    if column:
        conn.execute(
            f"UPDATE import_batch SET status = ?, {column} = ? WHERE id = ?",
            (status, now, batch_id),
        )
    else:
        conn.execute("UPDATE import_batch SET status = ? WHERE id = ?", (status, batch_id))


def edited_entries(conn: sqlite3.Connection, batch_id: int) -> int:
    return conn.execute(
        """SELECT count(*) FROM entry e JOIN import_batch b ON b.id = e.batch_id
           WHERE e.batch_id = ? AND (e.updated_at > b.confirmed_at OR e.deleted_at IS NOT NULL)""",
        (batch_id,),
    ).fetchone()[0]


def delete_batch_entries(conn: sqlite3.Connection, batch_id: int) -> int:
    conn.execute(
        "UPDATE staged_row SET entry_id = NULL WHERE entry_id IN "
        "(SELECT id FROM entry WHERE batch_id = ?)",
        (batch_id,),
    )
    conn.execute("DELETE FROM statement_match WHERE batch_id = ?", (batch_id,))
    return conn.execute("DELETE FROM entry WHERE batch_id = ?", (batch_id,)).rowcount


def statement_batches(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT b.*,
             (SELECT group_concat(DISTINCT f.file_name) FROM staged_row st
                JOIN raw_statement_row r ON r.id = st.raw_statement_row_id
                JOIN source_file f ON f.id = r.source_file_id WHERE st.batch_id = b.id) AS files,
             (SELECT count(*) FROM staged_row WHERE batch_id = b.id) AS lines,
             (SELECT count(*) FROM entry WHERE batch_id = b.id) AS entries,
             (SELECT count(*) FROM statement_match WHERE batch_id = b.id) AS matches
           FROM import_batch b WHERE b.kind = 'statement' ORDER BY b.id DESC"""
    ).fetchall()
