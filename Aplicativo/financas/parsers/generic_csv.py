"""Any bank CSV with a header row: the import template or a bank's own export.

Columns are found by name, ignoring case, accents and punctuation: a date, a description and
either one signed value or separate debit/credit columns; an id column is optional.
Separator `;`, `,` or tab; dates dd/mm/yyyy, dd/mm/yy or yyyy-mm-dd; amounts in any style
`parse_bank_amount` accepts. Bank title rows above the header and blank rows are not
transactions. Balance/total rows and rows without a value are left out and reported as warnings.
"""

import csv
import io
import re
import unicodedata
from datetime import date, datetime

from financas.money import parse_bank_amount
from financas.parsers.statement import (
    AccountChoice,
    ParsedStatement,
    StatementError,
    StatementLine,
    decode,
)

FORMAT = "generic_csv"
TEMPLATE_HEADER = ["Data", "Descrição", "Valor", "Identificador"]
HEADER_SEARCH_ROWS = 30


def normalize(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain.lower()).split())


def _names(*names: str) -> frozenset[str]:
    return frozenset(normalize(n) for n in names)


DATE = _names(
    "Data", "Date", "Data lançamento", "Data de lançamento", "Data do lançamento",
    "Data movimento", "Data da transação", "Data transação", "Dt. lançamento", "Data compra",
)  # fmt: skip
TEXT = _names(
    "Descrição", "Description", "Histórico", "Lançamento", "Lançamentos", "Detalhes", "Title",
    "Memo", "Estabelecimento", "Descrição do lançamento", "Histórico do lançamento",
)  # fmt: skip
VALUE = _names("Valor", "Valor (R$)", "Valor R$", "Amount", "Quantia", "Valor em R$")
DEBIT = _names("Débito", "Débito (R$)", "Saída", "Saídas", "Valor débito", "Debit")
CREDIT = _names("Crédito", "Crédito (R$)", "Entrada", "Entradas", "Valor crédito", "Credit")
IDENT = _names(
    "Identificador", "ID", "Id transação", "Documento", "Nº documento", "Número documento",
    "Num. documento", "Doc", "Nr. documento", "Código",
)  # fmt: skip
NOT_A_TRANSACTION = re.compile(r"^(saldo|total|s\s*a\s*l\s*d\s*o)\b", re.I)
DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y")


def _find(header: list[str], names: frozenset[str]) -> int | None:
    for index, cell in enumerate(header):
        if normalize(cell) in names:
            return index
    return None


class _Columns:
    def __init__(self, header: list[str]):
        self.date, self.text = _find(header, DATE), _find(header, TEXT)
        self.value = _find(header, VALUE)
        self.debit, self.credit = _find(header, DEBIT), _find(header, CREDIT)
        self.ident = _find(header, IDENT)

    @property
    def complete(self) -> bool:
        has_amount = self.value is not None or (self.debit is not None and self.credit is not None)
        return self.date is not None and self.text is not None and has_amount


def _locate_header(text: str) -> tuple[str, int, list[list[str]], _Columns] | None:
    """Try each separator; the header is the first row naming date, text and amount."""
    for delimiter in (";", "\t", ","):
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        for index, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
            columns = _Columns([c.strip() for c in row])
            if columns.complete:
                return delimiter, index, rows, columns
    return None


def parse_date(text: str) -> str:
    token = text.strip().split(" ")[0].split("T")[0]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(token, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"data inválida: {text!r}")


def _cell(row: list[str], index: int | None) -> str:
    return row[index].strip() if index is not None and index < len(row) else ""


def _amount(row: list[str], cols: _Columns) -> int | None:
    if cols.value is not None:
        raw = _cell(row, cols.value)
        return parse_bank_amount(raw) if raw else None
    debit, credit = _cell(row, cols.debit), _cell(row, cols.credit)
    if debit and credit:
        raise ValueError("débito e crédito preenchidos na mesma linha")
    if debit:
        return -abs(parse_bank_amount(debit))
    if credit:
        return abs(parse_bank_amount(credit))
    return None


def _cells(header: list[str], row: list[str]) -> dict[str, str]:
    """Row exactly as read, keyed by header name (blank or repeated names get a position)."""
    out: dict[str, str] = {}
    for index, value in enumerate(row):
        name = header[index].strip() if index < len(header) else ""
        key = name if name and name not in out else f"coluna {index + 1}"
        out[key] = value
    return out


def parse(file_name: str, data: bytes, account: AccountChoice) -> ParsedStatement:
    found = _locate_header(decode(data))
    if found is None:
        raise StatementError(
            f"{file_name}: não encontrei o cabeçalho com Data, Descrição e Valor "
            "(ou Débito e Crédito). Use o arquivo modelo da tela Importar."
        )
    _, header_index, rows, cols = found
    header = rows[header_index]
    lines, warnings, errors = [], [], []
    for index, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if not any(c.strip() for c in row):
            continue
        number, text = index, _cell(row, cols.text)
        if len(row) > len(header) and any(c.strip() for c in row[len(header) :]):
            errors.append(f"linha {number}: {len(row)} colunas (esperado {len(header)})")
            continue
        try:
            amount = _amount(row, cols)
            if amount is None or NOT_A_TRANSACTION.match(text):
                reason = "saldo/total" if NOT_A_TRANSACTION.match(text) else "sem valor"
                warnings.append(f"{file_name}, linha {number} deixada de fora ({reason}): {text}")
                continue
            if not text:
                raise ValueError("descrição vazia")
            iso = parse_date(_cell(row, cols.date))
        except ValueError as exc:
            errors.append(f"linha {number}: {exc}")
            continue
        if account.invert_sign:
            amount = -amount
        bank_id = _cell(row, cols.ident) or None
        lines.append(StatementLine(number, _cells(header, row), iso, amount, text, bank_id))
    if errors:
        raise StatementError(f"{file_name}: " + "; ".join(errors))
    if not lines:
        raise StatementError(f"{file_name}: nenhum lançamento no arquivo")
    return ParsedStatement(FORMAT, account.name, lines, account.kind, warnings)


def template_csv(today: date) -> str:
    """The import template users copy their own sheets into (fictitious rows)."""
    day = today.replace(day=1)
    rows = [
        TEMPLATE_HEADER,
        [f"{day:%d/%m/%Y}", "Salário Empresa Exemplo", "5200,00", ""],
        [f"{day:%d/%m/%Y}", "Mercado Bom Preço", "-287,35", ""],
        [f"{day:%d/%m/%Y}", "Aplicação Reserva", "-1000,00", ""],
        [f"{day:%d/%m/%Y}", "Conta de luz", "-142,18", ""],
    ]
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=";", lineterminator="\r\n").writerows(rows)
    return buffer.getvalue()
