"""One-shot, idempotent migration of the spreadsheet history and legacy rules into the DB."""

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from financas.db import backup, transaction
from financas.money import to_milli
from financas.parsers import master_sheet, rules_csv
from financas.repositories import ingest
from financas.services.history import find_exact_duplicates, to_entry

SHEET_FORMAT = "master_sheet"


class SpreadsheetChangedError(Exception):
    """The spreadsheet differs from the version already migrated."""


@dataclass
class MigrationResult:
    status: str  # "migrated" or "unchanged"
    sha256: str
    entries: int = 0
    rejected: int = 0
    skipped: list[master_sheet.SkippedRow] = field(default_factory=list)
    alerts: Counter = field(default_factory=Counter)
    budget_rows: int = 0
    backup: Path | None = None


def migrate_history(
    conn: sqlite3.Connection, sheet_path: Path, backups_dir: Path, now: datetime
) -> MigrationResult:
    sha_before = master_sheet.file_sha256(sheet_path)
    existing = ingest.find_source_file(conn, SHEET_FORMAT)
    if existing is not None:
        if existing["sha256"] == sha_before:
            return MigrationResult("unchanged", sha_before)
        raise SpreadsheetChangedError(
            "A planilha mudou desde a migração (hash diferente). Nada foi alterado. "
            "Para substituir o histórico pela versão nova: migrate-history --replace"
        )

    loaded = master_sheet.load(sheet_path)
    if loaded.sha256 != sha_before:
        raise SpreadsheetChangedError("A planilha mudou durante a leitura. Tente de novo.")
    history = master_sheet.read_history(loaded.workbook)
    budget = master_sheet.read_budget(loaded.workbook)

    result = MigrationResult("migrated", sha_before, skipped=history.skipped)
    result.backup = backup(conn, backups_dir, "history")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        _write_history(conn, history, budget, sheet_path.name, sha_before, stamp, result)

    if master_sheet.file_sha256(sheet_path) != sha_before:
        raise RuntimeError("hash da planilha mudou após a migração")
    return result


def replace_history(
    conn: sqlite3.Connection, sheet_path: Path, backups_dir: Path, now: datetime
) -> MigrationResult:
    """Retire the migrated history and migrate the current spreadsheet version.

    Only allowed while nothing depends on the old history rows: no confirmed or pending
    statement import and no edited history entry. Old raw rows stay (immutable audit).
    """
    old = ingest.find_source_file(conn, SHEET_FORMAT)
    if old is None:
        return migrate_history(conn, sheet_path, backups_dir, now)
    if old["sha256"] == master_sheet.file_sha256(sheet_path):
        return MigrationResult("unchanged", old["sha256"])
    blockers = conn.execute(
        """SELECT (SELECT count(*) FROM import_batch
                   WHERE kind = 'statement' AND status IN ('pending', 'active')),
                  (SELECT count(*) FROM entry WHERE batch_id = ?
                   AND (updated_at IS NOT NULL OR deleted_at IS NOT NULL
                        OR status <> 'confirmed'))""",
        (old["batch_id"],),
    ).fetchone()
    if blockers[0] or blockers[1]:
        raise SpreadsheetChangedError(
            "Não é possível substituir o histórico: já existem importações de extratos "
            "ou lançamentos do histórico editados."
        )
    loaded = master_sheet.load(sheet_path)
    history = master_sheet.read_history(loaded.workbook)
    budget = master_sheet.read_budget(loaded.workbook)
    result = MigrationResult("replaced", loaded.sha256, skipped=history.skipped)
    result.backup = backup(conn, backups_dir, "replace")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        conn.execute("DELETE FROM review_alert WHERE batch_id = ?", (old["batch_id"],))
        conn.execute("DELETE FROM entry WHERE batch_id = ?", (old["batch_id"],))
        conn.execute(
            "UPDATE import_batch SET status = 'undone', undone_at = ? WHERE id = ?",
            (stamp, old["batch_id"]),
        )
        _write_history(conn, history, budget, sheet_path.name, loaded.sha256, stamp, result)
    if master_sheet.file_sha256(sheet_path) != loaded.sha256:
        raise RuntimeError("hash da planilha mudou após a migração")
    return result


def _write_history(conn, history, budget, file_name, sha, now, result) -> None:
    mappings = ingest.load_mappings(conn)
    batch_id = ingest.create_batch(conn, "history", now, f"Migração de {file_name}")
    file_id = ingest.create_source_file(
        conn, batch_id, file_name, sha, SHEET_FORMAT, len(history.rows)
    )
    ids: dict[int, tuple[int | None, int]] = {}
    drafts = []

    def alert(kind, detail, entry_id=None, raw_id=None, group_key=None):
        ingest.insert_alert(conn, batch_id, kind, detail, now, entry_id, raw_id, group_key)
        result.alerts[kind] += 1

    for row in history.rows:
        cells = {k: master_sheet.encode_cell(v) for k, v in row.cells.items()}
        raw_id = ingest.insert_raw_sheet_row(
            conn, file_id, master_sheet.HISTORY_SHEET, row.row_number, cells
        )
        draft, issues = to_entry(row, mappings)
        entry_id = None
        if draft is not None:
            ingest.ensure_lookups(conn, "category", [draft.category])
            ingest.ensure_lookups(conn, "motive", [draft.motive])
            ingest.ensure_lookups(conn, "payment_method", [draft.payment_method])
            entry_id = ingest.insert_entry(conn, batch_id, raw_id, draft, now)
            drafts.append(draft)
            result.entries += 1
        else:
            result.rejected += 1
        ids[row.row_number] = (entry_id, raw_id)
        for issue in issues:
            alert(issue.kind, issue.detail, entry_id, raw_id, issue.group_key)

    for group in find_exact_duplicates(drafts):
        key = "dup:" + ",".join(map(str, group))
        detail = "Linhas " + ", ".join(map(str, group)) + " idênticas (data, item, valor, forma)"
        for n in group:
            alert("exact_duplicate", detail, *ids[n], group_key=key)

    for skipped in history.skipped:
        alert("skipped_row", f"linha {skipped.row_number}: {skipped.reason}")

    limits = []
    for name, value in budget:
        category = mappings.get(("category", name), name)
        limit = to_milli(value)
        if limit > 0:
            raise ValueError(f"orçamento de '{name}' deveria ser negativo ou zero: {value!r}")
        limits.append((category, limit))
    result.budget_rows = ingest.seed_budget_if_empty(conn, limits, now)


@dataclass(frozen=True)
class RulesResult:
    inserted: int
    already_present: int


def seed_rules(conn: sqlite3.Connection, csv_path: Path, now: datetime) -> RulesResult:
    """Insert legacy rules whose key is not in the DB yet (learned rules are never overwritten)."""
    rows = rules_csv.read_rules(csv_path)
    stamp = now.isoformat(timespec="seconds")
    inserted = 0
    with transaction(conn):
        mappings = ingest.load_mappings(conn)
        for r in rows:
            rule = {
                "key": r.key,
                "item": r.item,
                "category": mappings.get(("category", r.category), r.category),
                "description": r.description,
                "motive": mappings.get(("motive", r.motive), r.motive),
                "payment_method": mappings.get(
                    ("payment_method", r.payment_method), r.payment_method
                ),
            }
            ingest.ensure_lookups(conn, "category", [rule["category"]])
            ingest.ensure_lookups(conn, "motive", [rule["motive"]])
            ingest.ensure_lookups(conn, "payment_method", [rule["payment_method"]])
            inserted += ingest.insert_rule_if_missing(conn, rule, stamp)
    return RulesResult(inserted, len(rows) - inserted)
