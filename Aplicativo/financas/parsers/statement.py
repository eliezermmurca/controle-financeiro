"""Common statement types and format detection by CSV header."""

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class StatementLine:
    row_number: int  # 1-based line number in the file (header is line 1)
    cells: dict[str, str]  # exactly as read
    date: str  # ISO
    amount_milli: int  # app sign: negative = money out
    text: str
    bank_id: str | None


@dataclass(frozen=True)
class ParsedStatement:
    format: str
    account_name: str
    lines: list[StatementLine]


class StatementError(ValueError):
    """A file that cannot be imported; message names the file and rows."""


def read_csv(file_name: str, data: bytes) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StatementError(f"{file_name}: o arquivo não está em UTF-8") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if not header:
        raise StatementError(f"{file_name}: arquivo vazio")
    header = [h.strip() for h in header]
    rows = []
    for number, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            raise StatementError(f"{file_name}, linha {number}: linha vazia no meio do arquivo")
        if len(values) != len(header):
            raise StatementError(
                f"{file_name}, linha {number}: {len(values)} colunas (esperado {len(header)})"
            )
        rows.append((number, dict(zip(header, values, strict=True))))
    return header, rows


def parse_rows(
    file_name: str,
    rows: list[tuple[int, dict[str, str]]],
    parse_line: Callable[[int, dict[str, str]], StatementLine],
) -> list[StatementLine]:
    """Parse every row; any bad row rejects the file with all problems listed."""
    lines, errors = [], []
    for number, cells in rows:
        try:
            lines.append(parse_line(number, cells))
        except ValueError as exc:
            errors.append(f"linha {number}: {exc}")
    if errors:
        raise StatementError(f"{file_name}: " + "; ".join(errors))
    if not lines:
        raise StatementError(f"{file_name}: nenhum lançamento no arquivo")
    return lines
