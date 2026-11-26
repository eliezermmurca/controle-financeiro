from pathlib import Path

import pytest

from financas.parsers.detect import parse_statement
from financas.parsers.statement import StatementError

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return parse_statement(name, (FIXTURES / name).read_bytes())


def test_card_file_detected_and_signs_inverted():
    parsed = load("card_2026-02.csv")
    assert parsed.format == "nubank_card"
    first = parsed.lines[0]
    assert (first.row_number, first.date, first.amount_milli) == (2, "2026-01-05", -21_400)
    payment = parsed.lines[5]
    assert payment.text == "Pagamento recebido" and payment.amount_milli == 1_234_560
    assert parsed.lines[4].text == 'IOF de "Paypal *Jogo"'


def test_account_file_detected_with_bank_ids():
    parsed = load("account_jan_a.csv")
    assert parsed.format == "nubank_account"
    assert parsed.lines[0].amount_milli == -240_000
    assert parsed.lines[2].amount_milli == 150_370
    assert parsed.lines[0].bank_id.endswith("0001")
    assert parsed.lines[0].cells["Descrição"].startswith("Pagamento de boleto")


def test_unknown_header_rejected():
    with pytest.raises(StatementError, match="não encontrei o cabeçalho"):
        parse_statement("x.csv", b"a,b\n1,2\n")


def test_bad_rows_reject_whole_file_listing_every_row():
    data = 'date,title,amount\n2026-01-05,A,"1,00"\n2026-13-01,B,"2,00"\n2026-01-07,C,abc\n'
    with pytest.raises(StatementError) as exc:
        parse_statement("ruim.csv", data.encode())
    assert "ruim.csv" in str(exc.value)
    assert "linha 3" in str(exc.value) and "linha 4" in str(exc.value)


def test_unreadable_and_empty_files_rejected():
    with pytest.raises(StatementError, match="não encontrei o cabeçalho"):
        parse_statement("x.csv", "Data,Valor\n".encode("utf-16"))
    with pytest.raises(StatementError, match="nenhum lançamento"):
        parse_statement("x.csv", b"date,title,amount\n")
