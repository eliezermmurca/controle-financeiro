"""Pick the statement parser: OFX by content, Nubank CSVs by exact header, else generic CSV."""

import csv

from financas.parsers import generic_csv, nubank_account, nubank_card, ofx
from financas.parsers.statement import (
    AccountChoice,
    ParsedStatement,
    decode,
    parse_rows,
    read_csv,
)

PARSERS = (nubank_card, nubank_account)
EXTENSIONS = (".csv", ".ofx", ".txt")


def parse_statement(
    file_name: str, data: bytes, account: AccountChoice | None = None
) -> ParsedStatement:
    account = account or AccountChoice()
    if ofx.looks_like_ofx(data):
        return ofx.parse(file_name, data, account)
    first_line = decode(data).splitlines()[0] if data.strip() else ""
    header = [h.strip() for h in next(csv.reader([first_line]), [])]
    for module in PARSERS:
        if module.matches(header):
            _, rows = read_csv(file_name, data)
            lines = parse_rows(file_name, rows, module.parse_line)
            return ParsedStatement(module.FORMAT, module.ACCOUNT, lines, module.KIND)
    return generic_csv.parse(file_name, data, account)
