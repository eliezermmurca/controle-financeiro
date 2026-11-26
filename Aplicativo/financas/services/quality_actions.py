"""Resolve data-quality alerts from the quality page. Only the treated layer changes."""

import sqlite3
from datetime import datetime

from financas.db import transaction
from financas.repositories import alerts as repo
from financas.repositories import ingest
from financas.services.validation import clean

FIELD_FOR_KIND = {
    "missing_category": "category",
    "missing_motive": "motive",
    "missing_description": "description",
    "missing_payment_method": "payment_method",
}
LOOKUP_FIELDS = {"category", "motive", "payment_method"}


def resolve(
    conn: sqlite3.Connection, alert_id: int, action: str, value: str | None, now: datetime
) -> str:
    """Apply one action. Returns a pt-BR confirmation; raises ValueError when not possible."""
    alert = repo.get(conn, alert_id)
    if alert is None or alert["status"] != "open":
        raise ValueError("pendência não encontrada ou já resolvida")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        if action == "dismiss":
            repo.close(conn, [alert_id], "dismissed", stamp)
            return "Pendência marcada como verificada."
        if action == "dismiss_group":
            ids = repo.open_ids(conn, alert["kind"], alert["group_key"])
            repo.close(conn, ids, "dismissed", stamp)
            return f"{len(ids)} pendência(s) marcadas como verificadas."
        if action == "dismiss_kind":
            ids = repo.open_ids(conn, alert["kind"])
            repo.close(conn, ids, "dismissed", stamp)
            return f"{len(ids)} pendência(s) deste tipo marcadas como verificadas."
        if action == "exclude_duplicates":
            return _exclude_duplicates(conn, alert, stamp)
        if action == "set_field":
            return _set_field(conn, alert, value, stamp)
        if action == "swap_installment":
            return _swap_installment(conn, alert, stamp)
    raise ValueError("ação desconhecida")


def _exclude_duplicates(conn, alert, stamp: str) -> str:
    if alert["kind"] != "exact_duplicate":
        raise ValueError("ação só vale para duplicatas")
    entries = repo.group_entries(conn, alert["group_key"])
    extras = entries[1:]
    repo.exclude_entries(conn, extras, stamp)
    repo.close(conn, repo.open_ids(conn, "exact_duplicate", alert["group_key"]), "resolved", stamp)
    return f"{len(extras)} lançamento(s) desconsiderado(s); o primeiro continua valendo."


def _set_field(conn, alert, value: str | None, stamp: str) -> str:
    column = FIELD_FOR_KIND.get(alert["kind"])
    text = clean(value)
    if column is None or alert["entry_id"] is None:
        raise ValueError("esta pendência não tem campo para preencher")
    if not text:
        raise ValueError("preencha o valor antes de salvar")
    if column in LOOKUP_FIELDS:
        ingest.ensure_lookups(conn, column, [text])
    repo.set_entry_field(conn, alert["entry_id"], column, text, stamp)
    repo.close(conn, [alert["id"]], "resolved", stamp)
    return "Lançamento atualizado."


def _swap_installment(conn, alert, stamp: str) -> str:
    if alert["kind"] != "invalid_installment" or alert["entry_id"] is None:
        raise ValueError("ação só vale para parcelas inválidas")
    cells = repo.raw_cells(alert)
    total, paid = (cells.get(k) for k in ("Parcela", "Parcela paga"))
    values = [c[1] if c else None for c in (total, paid)]
    if not all(isinstance(v, int) for v in values) or not 1 <= values[0] <= values[1]:
        raise ValueError("não dá para inverter: valores da planilha não formam uma parcela válida")
    repo.set_installment(conn, alert["entry_id"], values[0], values[1], stamp)
    repo.close(conn, [alert["id"]], "resolved", stamp)
    return f"Parcela ajustada para {values[0]}/{values[1]}."


def bulk_swap_installments(conn: sqlite3.Connection, now: datetime) -> int:
    """Swap every open invalid-installment alert that can be swapped."""
    done = 0
    for alert_id in repo.open_ids(conn, "invalid_installment"):
        try:
            resolve(conn, alert_id, "swap_installment", None, now)
            done += 1
        except ValueError:
            continue
    return done


def recheck_duplicates(conn: sqlite3.Connection, now: datetime) -> int:
    """Apply the current duplicate rule (description included) to open duplicate alerts.

    Rows whose description differs from every other row of their group are dismissed;
    groups that split into several same-description subgroups get their own keys.
    Returns how many alerts were dismissed.
    """
    stamp = now.isoformat(timespec="seconds")
    dismissed = 0
    rows = conn.execute(
        """SELECT a.id, a.group_key, COALESCE(e.description, '') AS description
           FROM review_alert a JOIN entry e ON e.id = a.entry_id
           WHERE a.kind = 'exact_duplicate' AND a.status = 'open' ORDER BY a.id"""
    ).fetchall()
    groups: dict[str, dict[str, list[int]]] = {}
    for r in rows:
        groups.setdefault(r["group_key"], {}).setdefault(r["description"], []).append(r["id"])
    with transaction(conn):
        for key, by_description in groups.items():
            subgroups = list(by_description.values())
            for index, ids in enumerate(subgroups):
                if len(ids) == 1:
                    dismissed += repo.close(conn, ids, "dismissed", stamp)
                elif len(subgroups) > 1:
                    conn.executemany(
                        "UPDATE review_alert SET group_key = ? WHERE id = ?",
                        [(f"{key}|{index}", alert_id) for alert_id in ids],
                    )
    return dismissed
