"""Pick the statement parser by the CSV header (only formats found in the statements folder)."""

from financas.parsers import nubank_account, nubank_card
from financas.parsers.statement import ParsedStatement, StatementError, parse_rows, read_csv

PARSERS = (nubank_card, nubank_account)


def parse_statement(file_name: str, data: bytes) -> ParsedStatement:
    header, rows = read_csv(file_name, data)
    for module in PARSERS:
        if module.matches(header):
            lines = parse_rows(file_name, rows, module.parse_line)
            return ParsedStatement(module.FORMAT, module.ACCOUNT, lines)
    raise StatementError(f"{file_name}: formato não reconhecido (cabeçalho {header})")
