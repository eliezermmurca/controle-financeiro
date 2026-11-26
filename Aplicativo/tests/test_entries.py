import csv
import io
import json
import sqlite3
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import pytest

from financas.db import connect, migrate
from financas.repositories import entries as repo
from financas.repositories import ingest
from financas.services import entries as svc
from financas.services import entry_edit
from financas.services.entries import EntryFilter
from financas.services.migration import migrate_history
from tests.synthetic_workbook import build

NOW = datetime(2026, 1, 1)
ALL = EntryFilter(start="2000-01-01", end="2100-12-31")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    migrate_history(c, build(tmp_path / "p.xlsx"), tmp_path / "bk", NOW)
    return c


def test_parse_filter_defaults_to_current_month():
    f, errors = svc.parse_filter({}, date(2026, 2, 14))
    assert (f.start, f.end, f.status, errors) == ("2026-02-01", "2026-02-28", "confirmed", [])


def test_parse_filter_reports_bad_values():
    f, errors = svc.parse_filter(
        {"inicio": "31/02/2026", "tipo": "x", "q": " a "}, date(2026, 1, 1)
    )
    assert len(errors) == 2 and f.kind is None and f.text == "a"
    assert svc.parse_filter(svc.filter_args(f), date(2026, 1, 1))[0] == f


def test_filters_and_summary(conn):
    january = EntryFilter(start="2025-01-01", end="2025-01-31")
    s = repo.summary(conn, january)
    assert (s["count"], s["income"], s["expense"]) == (4, 2_000_000, -49_115)
    no_category = EntryFilter(start="2000-01-01", end="2100-01-01", category=EntryFilter.NONE)
    assert [r["item"] for r in repo.search(conn, no_category)] == ["Mercado A"]
    assert (
        repo.summary(conn, EntryFilter(start="2000-01-01", end="2100-01-01", text="loja"))["count"]
        == 1
    )
    assert (
        repo.summary(conn, EntryFilter(start="2000-01-01", end="2100-01-01", text="%"))["count"]
        == 0
    )
    assert (
        repo.summary(conn, EntryFilter(start="2000-01-01", end="2100-01-01", kind="income"))[
            "count"
        ]
        == 2
    )


def test_edit_and_soft_delete_never_touch_raw_layer(conn):
    raw_before = conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0]
    entry = repo.search(conn, ALL)[-1]
    form = svc.form_values(entry) | {
        "item": "Novo nome",
        "category": "Nova Cat",
        "status": "excluded",
    }
    values, errors = svc.validate_edit(form)
    assert errors == []
    ingest.ensure_lookups(conn, "category", [values["category"]])
    repo.update(conn, entry["id"], values, "2026-01-02T00:00:00")
    edited = repo.get(conn, entry["id"])
    assert (edited["item"], edited["status"], edited["updated_at"]) == (
        "Novo nome", "excluded", "2026-01-02T00:00:00",
    )  # fmt: skip
    assert repo.soft_delete(conn, entry["id"], "2026-01-03T00:00:00") == 1
    assert repo.get(conn, entry["id"]) is None
    raw_after = conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0]
    assert raw_after == raw_before


def test_edit_validation_rejects_inconsistent_values():
    form = {"date": "2026-01-01", "amount_milli": "10,00", "kind": "expense", "item": ""}
    _, errors = svc.validate_edit(form)
    assert "Item é obrigatório" in errors
    assert any("Gasto de valor negativo" in e for e in errors)


def test_excel_export_totals_equal_screen_totals(conn):
    rows = repo.search(conn, ALL)
    summary = repo.summary(conn, ALL)
    wb = openpyxl.load_workbook(io.BytesIO(svc.build_xlsx(rows, summary)))
    sheet = wb["Lançamentos"]
    assert [c.value for c in sheet[1]] == svc.EXPORT_HEADER
    data = list(sheet.iter_rows(min_row=2, values_only=True))
    assert len(data) == summary["count"]
    by_kind = {"Ganho": Decimal(0), "Gasto": Decimal(0), "Transferência": Decimal(0)}
    for row in data:
        by_kind[row[6]] += Decimal(str(row[9]))
    assert by_kind["Ganho"] * 1000 == summary["income"]
    assert by_kind["Gasto"] * 1000 == summary["expense"]
    resume = dict(wb["Resumo"].iter_rows(values_only=True))
    assert Decimal(str(resume["Gastos"])) * 1000 == summary["expense"]
    assert isinstance(data[0][0], datetime)


def test_csv_export_uses_pt_br_numbers(conn):
    rows = repo.search(conn, ALL)
    text = svc.build_csv(rows).decode("utf-8-sig")
    lines = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert lines[0] == svc.EXPORT_HEADER and len(lines) == len(rows) + 1
    assert "-38,615" in {line[9] for line in lines[1:]}
    total = sum(Decimal(line[9].replace(",", ".")) for line in lines[1:])
    s = repo.summary(conn, ALL)
    assert total * 1000 == s["income"] + s["expense"] + s["transfer"]
    assert json.dumps(lines)  # serializable, no stray types


def test_manual_entry_has_its_own_raw_record_and_counts(conn):
    before = repo.summary(conn, ALL)["expense"]
    form = {
        "date": "2025-01-20", "amount_milli": "-35,50", "kind": "expense",
        "status": "confirmed", "item": "Feira", "category": "Alimentação",
        "description": "Dinheiro", "motive": "", "payment_method": "Dinheiro",
        "installment_number": "", "installment_total": "",
    }  # fmt: skip
    entry_id, errors = entry_edit.create_manual(conn, form, NOW)
    assert errors == []
    assert repo.summary(conn, ALL)["expense"] == before - 35_500
    raw = conn.execute(
        "SELECT r.cells_json FROM entry e JOIN raw_manual_row r ON r.id = e.raw_manual_row_id "
        "WHERE e.id = ?",
        (entry_id,),
    ).fetchone()[0]
    assert '"Feira"' in raw
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE raw_manual_row SET cells_json = '{}'")
    _, errors = entry_edit.create_manual(conn, form | {"item": "", "amount_milli": "10"}, NOW)
    assert "Item é obrigatório" in errors
