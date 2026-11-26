"""Bulk changes on entries and management of the editable lists (categories, motives, forms).

Only the treated layer changes; raw rows are never touched.
"""

import sqlite3
from datetime import datetime

from financas.db import transaction
from financas.repositories import ingest
from financas.services.validation import clean

BULK_FIELDS = {"category", "motive", "payment_method", "description", "item", "status"}
LISTS = {
    "category": (
        "Categorias", (("entry", "category"), ("rule", "category"), ("budget", "category"))
    ),
    "motive": ("Motivos", (("entry", "motive"), ("rule", "motive"))),
    "payment_method": (
        "Formas de pagamento", (("entry", "payment_method"), ("rule", "payment_method"))
    ),
}  # fmt: skip


def bulk_update(
    conn: sqlite3.Connection, entry_ids: list[int], field: str, value: str | None, now: datetime
) -> int:
    """Set one field on many entries. Empty value clears optional fields."""
    if field not in BULK_FIELDS:
        raise ValueError("campo não pode ser alterado em massa")
    if not entry_ids:
        raise ValueError("nenhum lançamento selecionado")
    text = clean(value)
    if field == "item" and not text:
        raise ValueError("Item não pode ficar vazio")
    if field == "status" and text not in ("confirmed", "excluded"):
        raise ValueError("situação inválida")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        if field in LISTS:
            ingest.ensure_lookups(conn, field, [text])
        marks = ",".join("?" for _ in entry_ids)
        return conn.execute(
            f"UPDATE entry SET {field} = ?, updated_at = ? "
            f"WHERE deleted_at IS NULL AND id IN ({marks})",
            (text, stamp, *entry_ids),
        ).rowcount


def bulk_delete(conn: sqlite3.Connection, entry_ids: list[int], now: datetime) -> int:
    if not entry_ids:
        raise ValueError("nenhum lançamento selecionado")
    stamp = now.isoformat(timespec="seconds")
    marks = ",".join("?" for _ in entry_ids)
    with transaction(conn):
        return conn.execute(
            f"UPDATE entry SET deleted_at = ?, updated_at = ? "
            f"WHERE deleted_at IS NULL AND id IN ({marks})",
            (stamp, stamp, *entry_ids),
        ).rowcount


# ------------------------------------------------------------------ editable lists
def list_usage(conn: sqlite3.Connection, kind: str) -> list[dict]:
    _, refs = LISTS[kind]
    out = []
    for (name,) in conn.execute(f"SELECT name FROM {kind} ORDER BY name"):
        counts = {
            table: conn.execute(
                f"SELECT count(*) FROM {table} WHERE {column} = ?"
                + (" AND deleted_at IS NULL" if table == "entry" else ""),
                (name,),
            ).fetchone()[0]
            for table, column in refs
        }
        out.append({"name": name, **counts})
    return out


def create(conn: sqlite3.Connection, kind: str, name: str | None) -> None:
    text = clean(name)
    if kind not in LISTS or not text:
        raise ValueError("informe um nome")
    with transaction(conn):
        ingest.ensure_lookups(conn, kind, [text])


def rename_or_merge(
    conn: sqlite3.Connection, kind: str, old: str, new: str | None, now: datetime
) -> str:
    """Rename a value; if the new name already exists, merge everything into it."""
    target = clean(new)
    if kind not in LISTS or not target:
        raise ValueError("informe o novo nome")
    if target == old:
        return "Nada mudou."
    _, refs = LISTS[kind]
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        if conn.execute(f"SELECT 1 FROM {kind} WHERE name = ?", (old,)).fetchone() is None:
            raise ValueError("item não encontrado")
        exists = conn.execute(f"SELECT 1 FROM {kind} WHERE name = ?", (target,)).fetchone()
        if not exists:  # plain rename: foreign keys cascade to entries, rules and budget
            conn.execute(f"UPDATE {kind} SET name = ? WHERE name = ?", (target, old))
            conn.execute(f"UPDATE entry SET updated_at = ? WHERE {kind} = ?", (stamp, target))
            message = f"'{old}' renomeado para '{target}'."
        else:
            for table, column in refs:
                if table == "budget":
                    has_target = conn.execute(
                        "SELECT 1 FROM budget WHERE category = ?", (target,)
                    ).fetchone()
                    if has_target:
                        conn.execute("DELETE FROM budget WHERE category = ?", (old,))
                        continue
                extra = ", updated_at = ?" if table == "entry" else ""
                params = (target, stamp, old) if table == "entry" else (target, old)
                conn.execute(f"UPDATE {table} SET {column} = ?{extra} WHERE {column} = ?", params)
            conn.execute(f"DELETE FROM {kind} WHERE name = ?", (old,))
            message = f"'{old}' juntado em '{target}'."
        conn.execute(
            "UPDATE value_mapping SET target_value = ? WHERE field = ? AND target_value = ?",
            (target, kind, old),
        )
    return message


def remove(conn: sqlite3.Connection, kind: str, name: str) -> None:
    """Delete an unused value (refuses when anything still uses it)."""
    usage = next((u for u in list_usage(conn, kind) if u["name"] == name), None)
    if usage is None:
        raise ValueError("item não encontrado")
    if any(v for k, v in usage.items() if k != "name"):
        raise ValueError(f"'{name}' ainda está em uso; junte com outro em vez de excluir")
    with transaction(conn):
        conn.execute(f"DELETE FROM {kind} WHERE name = ?", (name,))
