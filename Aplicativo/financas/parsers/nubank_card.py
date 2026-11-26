"""Nubank credit card invoice CSV: header `date,title,amount`, ISO dates, pt-BR amounts.

Purchases are positive in the file; they become negative (money out) in the app.
"""

from datetime import date

from financas.money import parse_brl
from financas.parsers.statement import StatementLine

HEADER = ["date", "title", "amount"]
KIND = "card"
FORMAT = "nubank_card"
ACCOUNT = "Nubank Cartão"


def matches(header: list[str]) -> bool:
    return header == HEADER


def parse_line(number: int, cells: dict[str, str]) -> StatementLine:
    iso = date.fromisoformat(cells["date"].strip()).isoformat()
    title = cells["title"].strip()
    if not title:
        raise ValueError("título vazio")
    return StatementLine(number, cells, iso, -parse_brl(cells["amount"]), title, None)
