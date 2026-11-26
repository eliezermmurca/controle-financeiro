"""Nubank checking account CSV: header `Data,Valor,Identificador,Descrição`.

Dates are dd/mm/yyyy, values dot-decimal (negative = money out), Identificador is a
unique transaction id used for deduplication.
"""

from datetime import datetime

from financas.money import parse_dot_decimal
from financas.parsers.statement import StatementLine

HEADER = ["Data", "Valor", "Identificador", "Descrição"]
KIND = "checking"
FORMAT = "nubank_account"
ACCOUNT = "Nubank Conta"


def matches(header: list[str]) -> bool:
    return header == HEADER


def parse_line(number: int, cells: dict[str, str]) -> StatementLine:
    iso = datetime.strptime(cells["Data"].strip(), "%d/%m/%Y").date().isoformat()
    text = cells["Descrição"].strip()
    if not text:
        raise ValueError("descrição vazia")
    bank_id = cells["Identificador"].strip() or None
    return StatementLine(number, cells, iso, parse_dot_decimal(cells["Valor"]), text, bank_id)
