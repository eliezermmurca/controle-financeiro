import sqlite3
from datetime import datetime

import pytest

from financas.db import connect, migrate
from financas.parsers.master_sheet import file_sha256
from financas.repositories import reports
from financas.services.migration import (
    SpreadsheetChangedError,
    migrate_history,
    replace_history,
    seed_rules,
)
from financas.services.reconciliation import compare, sheet_totals
from tests.synthetic_workbook import DEFAULT_ROWS, build, history_row

NOW = datetime(2026, 1, 1, 12, 0)


@pytest.fixture
def env(tmp_path):
    sheet = build(tmp_path / "planilha.xlsx")
    conn = connect(tmp_path / "data" / "financas.db")
    migrate(conn, tmp_path / "backups")
    return conn, sheet, tmp_path / "backups"


def test_migration_loads_every_row_and_keeps_sheet_hash(env):
    conn, sheet, backups = env
    before = file_sha256(sheet)
    result = migrate_history(conn, sheet, backups, NOW)
    assert result.status == "migrated"
    assert result.entries == len(DEFAULT_ROWS) and result.rejected == 0
    assert [s.reason for s in result.skipped] == [
        "linha vazia (só fórmulas pré-preenchidas)",
        "linha de totais da tabela",
    ]
    assert file_sha256(sheet) == before
    assert reports.counts(conn)["raw_rows"] == len(DEFAULT_ROWS)
    assert list(backups.glob("financas_*_history.db"))


def test_migration_is_idempotent(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    again = migrate_history(conn, sheet, backups, NOW)
    assert again.status == "unchanged"
    assert reports.counts(conn)["entries"] == len(DEFAULT_ROWS)


def test_changed_spreadsheet_is_refused(env, tmp_path):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    rows = [*DEFAULT_ROWS, history_row(datetime(2025, 3, 1), "Nova", "Lazer", -1)]
    build(sheet, rows)
    with pytest.raises(SpreadsheetChangedError):
        migrate_history(conn, sheet, backups, NOW)


def test_reconciliation_has_zero_difference_per_month(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    batch = reports.history_batch_id(conn)
    totals, problems = sheet_totals(reports.raw_history_rows(conn, batch))
    diffs = compare(totals, reports.entry_monthly_totals(conn, batch))
    assert problems == []
    assert all(d.ok for d in diffs)
    jan = next(d for d in diffs if d.month == "2025-01")
    assert (jan.sheet_income, jan.sheet_expense) == (2_000_000, -49_115)
    feb = next(d for d in diffs if d.month == "2025-02")
    assert feb.app_expense == -300  # 0.1 + 0.2 summed exactly


def test_alerts_flag_problems_without_fixing_them(env):
    conn, sheet, backups = env
    result = migrate_history(conn, sheet, backups, NOW)
    assert result.alerts["exact_duplicate"] == 2
    assert result.alerts["missing_category"] == 1
    assert result.alerts["sub_cent_value"] == 1
    assert result.alerts["name_variant"] == 2
    assert result.alerts["skipped_row"] == 2
    statuses = {r[0] for r in conn.execute("SELECT status FROM entry")}
    assert statuses == {"confirmed"}
    raw = conn.execute("SELECT cells_json FROM raw_sheet_row WHERE row_number = 6").fetchone()[0]
    assert '"Vestuario"' in raw and '"Pix"' in raw and '"-38.615"' in raw


def test_budget_seeded_with_normalized_categories(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    budget = dict(conn.execute("SELECT category, limit_milli FROM budget"))
    assert budget == {"Alimentação": -700_000, "Higiene": -55_000, "Aluguel": 0}


def test_future_entries_are_outside_realized_totals(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    assert [r["date"] for r in reports.future_entries(conn, "2026-01-01")] == ["2099-01-01"]
    months = {r[0] for r in conn.execute("SELECT month FROM v_monthly_totals")}
    assert "2099-01" not in months


def test_raw_layer_is_immutable(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE raw_sheet_row SET cells_json = '{}'")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM raw_sheet_row")


def test_renaming_a_category_cascades(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    conn.execute("UPDATE category SET name = 'Comida' WHERE name = 'Alimentação'")
    assert conn.execute("SELECT count(*) FROM entry WHERE category = 'Comida'").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM budget WHERE category = 'Comida'").fetchone()[0] == 1


def test_rules_seed_is_idempotent_and_normalizes(env, tmp_path):
    conn, _, _ = env
    csv_path = tmp_path / "regras.csv"
    csv_path.write_text(
        "﻿chave;Item;Categoria;Descrição;Motivo;Forma\n"
        "CARTAO: LOJA B;Loja B;Vestuario;Roupa;Necessário;Crédito\n"
        "PIX ENVIADO: FULANO;Fulano;;;;Pix\n",
        encoding="utf-8",
    )
    first = seed_rules(conn, csv_path, NOW)
    second = seed_rules(conn, csv_path, NOW)
    assert (first.inserted, second.inserted, second.already_present) == (2, 0, 2)
    row = conn.execute("SELECT category, payment_method FROM rule WHERE key = 'CARTAO: LOJA B'")
    assert tuple(row.fetchone()) == ("Vestuário", "Crédito")


def test_replace_history_swaps_in_new_version(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    rows = [r for i, r in enumerate(DEFAULT_ROWS) if i != 1]  # user deleted the duplicate
    build(sheet, rows)
    result = replace_history(conn, sheet, backups, NOW)
    assert result.status == "replaced" and result.entries == len(rows)
    assert reports.counts(conn)["entries"] == len(rows)
    assert result.alerts["exact_duplicate"] == 0
    batch = reports.history_batch_id(conn)
    totals, _ = sheet_totals(reports.raw_history_rows(conn, batch))
    assert all(d.ok for d in compare(totals, reports.entry_monthly_totals(conn, batch)))
    assert migrate_history(conn, sheet, backups, NOW).status == "unchanged"


def test_replace_history_refused_after_statement_import(env):
    conn, sheet, backups = env
    migrate_history(conn, sheet, backups, NOW)
    conn.execute(
        "INSERT INTO import_batch (kind, status, created_at) VALUES ('statement', 'active', 'x')"
    )
    build(sheet, DEFAULT_ROWS[:3])
    with pytest.raises(SpreadsheetChangedError, match="Não é possível"):
        replace_history(conn, sheet, backups, NOW)
