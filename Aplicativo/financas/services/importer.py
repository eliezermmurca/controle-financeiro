"""Statement import workflow: stage (preview) → review edits → confirm, plus discard and undo.

Nothing reaches the treated layer before `confirm`. Raw rows are stored at upload time.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from financas.db import backup, transaction
from financas.parsers.detect import EXTENSIONS, parse_statement
from financas.parsers.statement import AccountChoice, StatementError
from financas.repositories import assets as assets_repo
from financas.repositories import ingest
from financas.repositories import statements as repo
from financas.services import classify, validation

MAX_FILE_BYTES = 2 * 1024 * 1024


@dataclass
class StageResult:
    batch_id: int | None
    errors: list[str] = field(default_factory=list)


def stage_upload(
    conn: sqlite3.Connection,
    files: list[tuple[str, bytes]],
    now: datetime,
    account: AccountChoice | None = None,
) -> StageResult:
    """Parse and classify uploaded statements into a pending batch for on-screen review.

    `account` names the account for files that do not carry one (generic CSV).
    Rows a parser leaves out (balances, totals) come back as warnings.
    """
    errors, parsed = [], []
    for name, data in files:
        if not name.lower().endswith(EXTENSIONS):
            errors.append(f"{name}: só arquivos .csv, .ofx ou .txt são aceitos")
        elif len(data) > MAX_FILE_BYTES:
            errors.append(f"{name}: arquivo maior que 2 MB")
        else:
            try:
                statement = parse_statement(name, data, account)
            except StatementError as exc:
                errors.append(str(exc))
                continue
            existing = repo.account_kind(conn, statement.account_name)
            if existing not in (None, statement.account_kind):
                errors.append(
                    f"{name}: a conta '{statement.account_name}' já existe como "
                    f"{'cartão' if existing == 'card' else 'conta corrente'}; escolha outro nome"
                )
                continue
            parsed.append((name, data, statement))
            errors.extend(statement.warnings)
    if not parsed:
        return StageResult(None, errors or ["Nenhum arquivo enviado."])

    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        batch_id = ingest.create_batch(conn, "statement", stamp, "Importação de extratos")
        conn.execute("UPDATE import_batch SET status = 'pending' WHERE id = ?", (batch_id,))
        aliases = repo.normalized_aliases(conn)
        rows, raw_ids = [], []
        for name, data, statement in parsed:
            sha = hashlib.sha256(data).hexdigest()
            file_id, created = repo.source_file_id(
                conn, batch_id, name, sha, statement.format, len(statement.lines)
            )
            ids = repo.raw_row_ids(conn, file_id, statement.lines, created)
            for staged in classify.stage_statement(statement, name, aliases):
                rows.append(staged)
                raw_ids.append(ids[staged.line.row_number])
        _classify(conn, rows)
        for _, _, statement in parsed:
            repo.ensure_account(conn, statement.account_name, statement.account_kind)
        accounts = repo.account_ids(conn)
        for position, (staged, raw_id) in enumerate(zip(rows, raw_ids, strict=True)):
            repo.insert_staged(conn, batch_id, raw_id, position, staged, accounts[staged.account])
    return StageResult(batch_id, errors)


def _classify(conn: sqlite3.Connection, rows: list[classify.Staged]) -> None:
    entries = repo.all_entries(conn)
    classify.skip_repeated_keys(rows, repo.known_keys(conn))
    classify.merge_iof(rows)
    classify.match_history(rows, repo.matchable_history(conn))
    previous = classify.flag_installments(rows, entries)
    classify.pair_refunds(rows)
    rules = repo.rules(conn)
    profiles = classify.item_profiles(entries)
    salary = classify.salary_profile(entries)
    for idx, row in enumerate(rows):
        if row.action == "import":
            classify.suggest(row, rules, profiles, previous.get(idx), salary)


# ------------------------------------------------------------------ review and confirm
def validate_edit(form: dict[str, str]) -> tuple[dict, list[str]]:
    """Validate one row of the review form. Returns stored values and error messages."""
    values, errors = validation.parse_entry_fields(form)
    values["action"] = "import" if form.get("action") == "import" else "skip"
    if values["action"] == "import":
        errors += validation.entry_rules(values)
    return values, errors


def save_review(
    conn: sqlite3.Connection, batch_id: int, forms: dict[int, dict[str, str]]
) -> dict[int, list[str]]:
    """Store the edited values of a pending batch. Returns errors per staged row id."""
    _require_status(conn, batch_id, "pending")
    current = {r["id"]: r for r in repo.staged_rows(conn, batch_id)}
    errors: dict[int, list[str]] = {}
    with transaction(conn):
        for staged_id, form in forms.items():
            if staged_id not in current:
                raise ValueError(f"linha {staged_id} não pertence ao lote {batch_id}")
            values, problems = validate_edit(form)
            for key in ("date", "amount_milli", "kind"):
                if values[key] is None or (key == "kind" and values[key] not in validation.KINDS):
                    values[key] = current[staged_id][key]
            repo.update_staged(conn, staged_id, values)
            if problems:
                errors[staged_id] = problems
    return errors


def confirm(
    conn: sqlite3.Connection,
    batch_id: int,
    forms: dict[int, dict[str, str]],
    backups_dir: Path,
    now: datetime,
) -> dict[int, list[str]]:
    """Save edits; if all rows are valid, write entries, history matches and learned rules."""
    _require_status(conn, batch_id, "pending")
    errors = save_review(conn, batch_id, forms)
    known = repo.known_keys(conn)
    seen: set[str] = set()
    for st in repo.staged_rows(conn, batch_id):
        if st["action"] != "import":
            continue
        if st["dedup_key"] in known or st["dedup_key"] in seen:
            errors.setdefault(st["id"], []).append(
                "esta linha do extrato já foi importada; marque 'Não importar'"
            )
        seen.add(st["dedup_key"])
    if errors:
        return errors
    backup(conn, backups_dir, "import")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        for st in repo.staged_rows(conn, batch_id):
            if st["action"] == "import":
                _write_entry(conn, batch_id, st, stamp)
            elif st["grp"] == "existing":
                _record_match(conn, batch_id, st, stamp)
        assets_repo.auto_link(conn)
        repo.set_batch_status(conn, batch_id, "active", stamp)
    return {}


def _write_entry(conn: sqlite3.Connection, batch_id: int, st: sqlite3.Row, now: str) -> None:
    for table in ("category", "motive", "payment_method"):
        ingest.ensure_lookups(conn, table, [st[table]])
    repo.insert_statement_entry(conn, batch_id, st, now)
    fields = {k: st[k] for k in ("item", "category", "description", "motive", "payment_method")}
    repo.upsert_learned_rule(conn, st["rule_key"], fields, now)


def _record_match(conn: sqlite3.Connection, batch_id: int, st: sqlite3.Row, now: str) -> None:
    entry_ids = json.loads(st["match_entry_ids_json"])
    repo.insert_match(conn, st["dedup_key"], entry_ids, batch_id)
    if len(entry_ids) == 1:
        e = repo.entry_fields(conn, entry_ids[0])
        fields = {k: e[k] for k in ("item", "category", "description", "motive", "payment_method")}
        repo.insert_rule_if_missing(conn, st["rule_key"], fields, now)


def discard(conn: sqlite3.Connection, batch_id: int, now: datetime) -> None:
    _require_status(conn, batch_id, "pending")
    with transaction(conn):
        repo.set_batch_status(conn, batch_id, "discarded", now.isoformat(timespec="seconds"))


@dataclass(frozen=True)
class UndoResult:
    done: bool
    edited: int
    removed: int = 0


def undo(
    conn: sqlite3.Connection, batch_id: int, backups_dir: Path, now: datetime, force: bool = False
) -> UndoResult:
    """Remove a confirmed batch's entries and matches. Warns first if any entry was edited."""
    _require_status(conn, batch_id, "active")
    edited = repo.edited_entries(conn, batch_id)
    if edited and not force:
        return UndoResult(False, edited)
    backup(conn, backups_dir, "undo")
    with transaction(conn):
        removed = repo.delete_batch_entries(conn, batch_id)
        repo.set_batch_status(conn, batch_id, "undone", now.isoformat(timespec="seconds"))
    return UndoResult(True, edited, removed)


def _require_status(conn: sqlite3.Connection, batch_id: int, status: str) -> None:
    batch = repo.batch(conn, batch_id)
    if batch is None or batch["kind"] != "statement" or batch["status"] != status:
        raise ValueError(f"lote {batch_id} não está em situação '{status}'")
