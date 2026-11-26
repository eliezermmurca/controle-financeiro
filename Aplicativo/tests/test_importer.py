from datetime import datetime
from pathlib import Path

import pytest

from financas.db import connect, migrate
from financas.money import format_input
from financas.repositories import statements as repo
from financas.services import importer
from financas.services.migration import migrate_history
from tests.synthetic_workbook import build, history_row

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 2, 1, 10, 0)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    repo.add_self_alias(c, "Fulano de Tal Teste")
    return c


def files(*names):
    return [(n, (FIXTURES / n).read_bytes()) for n in names]


def default_forms(conn, batch_id, **overrides):
    forms = {}
    for st in repo.staged_rows(conn, batch_id):
        form = {
            "action": st["action"],
            "date": st["date"],
            "amount_milli": format_input(st["amount_milli"]),
            "kind": st["kind"],
            "item": st["item"] or "Escolhido",
            "category": st["category"] or "",
            "description": st["description"] or "",
            "motive": st["motive"] or "",
            "payment_method": st["payment_method"] or "",
            "installment_number": str(st["installment_number"] or ""),
            "installment_total": str(st["installment_total"] or ""),
        }
        form.update(overrides.get(st["source_text"], {}))
        forms[st["id"]] = form
    return forms


def run_import(conn, tmp_path, *names):
    staged = importer.stage_upload(conn, files(*names), NOW)
    assert staged.errors == []
    errors = importer.confirm(
        conn, staged.batch_id, default_forms(conn, staged.batch_id), tmp_path / "bk", NOW
    )
    assert errors == {}
    return staged.batch_id


def entry_count(conn):
    return conn.execute("SELECT count(*) FROM entry").fetchone()[0]


def totals(conn):
    return conn.execute(
        "SELECT kind, SUM(amount_milli) FROM entry GROUP BY kind ORDER BY kind"
    ).fetchall()


def test_staging_writes_nothing_to_treated_layer(conn):
    staged = importer.stage_upload(conn, files("card_2026-02.csv"), NOW)
    assert entry_count(conn) == 0
    assert repo.batch(conn, staged.batch_id)["status"] == "pending"
    assert conn.execute("SELECT count(*) FROM raw_statement_row").fetchone()[0] == 9


def test_confirm_imports_new_rows_and_learns_rules(conn, tmp_path):
    run_import(conn, tmp_path, "card_2026-02.csv")
    # 9 lines - payment - IOF merged = 7 entries
    assert entry_count(conn) == 7
    game = conn.execute("SELECT amount_milli FROM entry WHERE source_text = 'Paypal *Jogo'")
    assert game.fetchone()[0] == -51_750
    assert (
        conn.execute("SELECT origin FROM rule WHERE key = 'CARTAO: PADARIA EXEMPLO'").fetchone()[0]
        == "learned"
    )
    assert list(tmp_path.joinpath("bk").glob("*_import.db"))


def test_reimporting_everything_adds_zero_rows(conn, tmp_path):
    run_import(conn, tmp_path, "card_2026-02.csv", "account_jan_a.csv", "account_jan_b.csv")
    before = entry_count(conn)
    staged = importer.stage_upload(
        conn, files("card_2026-02.csv", "account_jan_a.csv", "account_jan_b.csv"), NOW
    )
    rows = repo.staged_rows(conn, staged.batch_id)
    assert all(r["action"] == "skip" for r in rows)
    importer.confirm(
        conn, staged.batch_id, default_forms(conn, staged.batch_id), tmp_path / "bk", NOW
    )
    assert entry_count(conn) == before


def test_overlapping_files_add_only_new_rows(conn, tmp_path):
    run_import(conn, tmp_path, "account_jan_a.csv")
    first = entry_count(conn)
    run_import(conn, tmp_path, "account_jan_b.csv")
    # file b: 8 lines, 2 already imported, invoice payment and automatic credit ignored
    assert entry_count(conn) == first + 4


def test_transfers_are_not_income_or_expense(conn, tmp_path):
    run_import(conn, tmp_path, "account_jan_a.csv")
    kinds = dict(conn.execute("SELECT source_text, kind FROM entry").fetchall())
    assert kinds["Aplicação RDB"] == "transfer"
    assert kinds["Resgate RDB"] == "transfer"
    to_self = [k for t, k in kinds.items() if "enviada pelo Pix - Fulano" in t]
    assert to_self == ["transfer"]


def test_undo_restores_previous_totals(conn, tmp_path):
    run_import(conn, tmp_path, "account_jan_a.csv")
    before = totals(conn)
    batch_id = run_import(conn, tmp_path, "account_jan_b.csv", "card_2026-02.csv")
    assert totals(conn) != before
    result = importer.undo(conn, batch_id, tmp_path / "bk", NOW)
    assert result.done and totals(conn) == before
    assert repo.batch(conn, batch_id)["status"] == "undone"
    # undone lines can be imported again
    staged = importer.stage_upload(conn, files("card_2026-02.csv"), NOW)
    assert any(r["action"] == "import" for r in repo.staged_rows(conn, staged.batch_id))


def test_undo_warns_when_rows_were_edited(conn, tmp_path):
    batch_id = run_import(conn, tmp_path, "account_jan_a.csv")
    conn.execute("UPDATE entry SET item = 'Editado', updated_at = '2999-01-01T00:00:00'")
    result = importer.undo(conn, batch_id, tmp_path / "bk", NOW)
    assert not result.done and result.edited > 0
    assert importer.undo(conn, batch_id, tmp_path / "bk", NOW, force=True).done


def test_validation_errors_block_confirm_and_keep_edits(conn, tmp_path):
    staged = importer.stage_upload(conn, files("account_jan_b.csv"), NOW)
    text = "Compra no débito - FARMACIA EXEMPLO"
    forms = default_forms(conn, staged.batch_id, **{text: {"item": " ", "amount_milli": "45,00"}})
    errors = importer.confirm(conn, staged.batch_id, forms, tmp_path / "bk", NOW)
    assert len(errors) == 1
    (problems,) = errors.values()
    assert "Item é obrigatório" in problems
    assert any("Gasto de valor negativo" in p for p in problems)
    assert entry_count(conn) == 0
    row = next(r for r in repo.staged_rows(conn, staged.batch_id) if r["source_text"] == text)
    assert row["amount_milli"] == 45_000


def test_history_matches_are_recorded_and_not_proposed_again(conn, tmp_path):
    sheet = build(tmp_path / "p.xlsx", [
        history_row(datetime(2026, 1, 9), "Padaria", "Alimentação", -72, "PIX"),
    ])  # fmt: skip
    migrate_history(conn, sheet, tmp_path / "bk", NOW)
    staged = importer.stage_upload(conn, files("account_jan_b.csv"), NOW)
    row = next(r for r in repo.staged_rows(conn, staged.batch_id) if "PADARIA" in r["source_text"])
    assert (row["grp"], row["action"]) == ("existing", "skip")
    importer.confirm(
        conn, staged.batch_id, default_forms(conn, staged.batch_id), tmp_path / "bk", NOW
    )
    assert conn.execute("SELECT count(*) FROM statement_match").fetchone()[0] == 1
    again = importer.stage_upload(conn, files("account_jan_b.csv"), NOW)
    row = next(r for r in repo.staged_rows(conn, again.batch_id) if "PADARIA" in r["source_text"])
    assert row["grp"] == "ignored" and "já importado" in row["notes_json"]


def test_flipping_an_already_imported_line_is_refused(conn, tmp_path):
    run_import(conn, tmp_path, "account_jan_a.csv")
    staged = importer.stage_upload(conn, files("account_jan_a.csv"), NOW)
    forms = default_forms(conn, staged.batch_id)
    for form in forms.values():
        form["action"] = "import"
    errors = importer.confirm(conn, staged.batch_id, forms, tmp_path / "bk", NOW)
    assert errors and all("já foi importada" in p[0] for p in errors.values())


def test_bad_files_reported_and_good_files_still_staged(conn):
    result = importer.stage_upload(
        conn, [("a.txt", b"x"), ("b.csv", b"a,b\n1,2\n"), *files("card_2026-02.csv")], NOW
    )
    assert result.batch_id is not None
    assert len(result.errors) == 2 and result.errors[0].startswith("a.txt")


def test_pending_batch_can_be_discarded(conn):
    staged = importer.stage_upload(conn, files("card_2026-02.csv"), NOW)
    importer.discard(conn, staged.batch_id, NOW)
    assert repo.batch(conn, staged.batch_id)["status"] == "discarded"
    with pytest.raises(ValueError):
        importer.confirm(conn, staged.batch_id, {}, Path("."), NOW)
