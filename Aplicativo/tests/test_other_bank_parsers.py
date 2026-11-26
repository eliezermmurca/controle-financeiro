from datetime import date, datetime
from pathlib import Path

import pytest

from financas.db import connect, migrate
from financas.parsers import generic_csv
from financas.parsers.detect import parse_statement
from financas.parsers.statement import AccountChoice, StatementError
from financas.services import classify, importer

FIXTURES = Path(__file__).parent / "fixtures"


def parse(name: str, account: AccountChoice | None = None):
    return parse_statement(name, (FIXTURES / name).read_bytes(), account)


def test_ofx_sgml_checking_names_the_bank_and_keeps_ids():
    parsed = parse("ofx_checking_sgml.ofx")
    assert (parsed.format, parsed.account_name) == ("ofx", "Itaú Conta")
    assert parsed.account_kind == "checking"
    assert [(ln.date, ln.amount_milli) for ln in parsed.lines] == [
        ("2026-11-05", 5_200_000), ("2026-11-07", -99_900), ("2026-11-10", -1_000_000),
    ]  # fmt: skip
    assert parsed.lines[2].text == "Aplicação CDB"  # Windows-1252 decoded
    assert parsed.lines[0].bank_id == "20261105001"
    assert parsed.lines[0].cells["MEMO"] == "SALARIO EMPRESA EXEMPLO"


def test_ofx_xml_card_uses_the_chosen_account_when_no_bank_is_named():
    parsed = parse("ofx_card_xml.ofx", AccountChoice("Cartão Exemplo", "checking"))
    assert (parsed.account_name, parsed.account_kind) == ("Cartão Exemplo", "card")
    assert [ln.amount_milli for ln in parsed.lines] == [-18_500, -18_500, -120_000, 900_000]
    assert parsed.lines[3].text == "Pagamento recebido"


def test_ofx_card_lines_classify_like_card_statements():
    parsed = parse("ofx_card_xml.ofx")
    staged = classify.stage_statement(parsed, "c.ofx", set())
    assert all(s.is_card for s in staged)
    assert len({s.dedup_key for s in staged}) == 4  # same purchase twice still counts twice
    assert (staged[2].installment_number, staged[2].installment_total) == (2, 5)
    assert staged[3].action == "skip"  # invoice payment


def test_generic_template_csv():
    parsed = parse("generic_template.csv", AccountChoice("Banco Exemplo", "checking"))
    assert (parsed.format, parsed.account_name) == ("generic_csv", "Banco Exemplo")
    assert [ln.amount_milli for ln in parsed.lines] == [5_200_000, -287_350, -1_000_000]
    assert parsed.lines[1].text == "Mercado Bom Preço" and parsed.warnings == []
    staged = classify.stage_statement(parsed, "m.csv", set())
    assert staged[2].kind == "transfer"  # "Aplicação ..." is an investment


def test_generic_bank_export_with_title_rows_debit_credit_and_balances():
    parsed = parse("generic_bank_debit_credit.csv")
    assert [(ln.row_number, ln.amount_milli) for ln in parsed.lines] == [
        (6, 250_000), (7, -23_400), (8, -142_180),
    ]  # fmt: skip
    assert parsed.lines[0].bank_id == "123"
    assert parsed.lines[1].cells["Lançamento"] == "COMPRA CARTAO DEBITO PADARIA"
    assert len(parsed.warnings) == 2 and "linha 5" in parsed.warnings[0]


def test_generic_csv_inverts_card_purchases_when_asked():
    data = b'Data,Descricao,Valor\n2026-11-03,Loja,"50,00"\n'
    parsed = parse_statement("c.csv", data, AccountChoice("Cartão X", "card", invert_sign=True))
    assert parsed.account_kind == "card" and parsed.lines[0].amount_milli == -50_000


def test_generic_csv_reports_every_bad_row():
    data = "Data;Descrição;Valor\n32/11/2026;A;1,00\n01/11/2026;B;abc\n01/11/2026;;3,00\n"
    with pytest.raises(StatementError) as exc:
        parse_statement("ruim.csv", data.encode())
    message = str(exc.value)
    assert "linha 2" in message and "linha 3" in message and "linha 4" in message


def test_template_parses_back():
    data = generic_csv.template_csv(date(2026, 11, 26)).encode("utf-8")
    assert len(parse_statement("modelo.csv", data).lines) == 4


def test_upload_creates_accounts_and_returns_warnings(tmp_path):
    conn = connect(tmp_path / "f.db")
    migrate(conn, tmp_path / "bk")
    files = [(n, (FIXTURES / n).read_bytes()) for n in
             ("ofx_checking_sgml.ofx", "generic_bank_debit_credit.csv")]  # fmt: skip
    result = importer.stage_upload(conn, files, datetime(2026, 11, 26), AccountChoice("Banco X"))
    assert result.batch_id is not None and len(result.errors) == 2  # the two balance rows
    names = {r[0] for r in conn.execute("SELECT name FROM account")}
    assert {"Itaú Conta", "Banco X"} <= names
    clash = importer.stage_upload(
        conn, files[1:], datetime(2026, 11, 26), AccountChoice("Banco X", "card")
    )
    assert clash.batch_id is None and "já existe" in clash.errors[0]
    conn.close()
