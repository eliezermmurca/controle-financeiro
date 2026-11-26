"""Read-only parser for PlanilhaMestre.xlsx (history table and the Avaliação sheet).

The workbook is read from an in-memory copy of its bytes, so the original file is
never opened for writing and the hash covers exactly the bytes that were parsed.
"""

import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import range_boundaries
from openpyxl.workbook import Workbook

HISTORY_SHEET = "DADOS - GeG"
HISTORY_TABLE = "Gastos6"
BUDGET_SHEET = "Avaliação"
EXPECTED_HEADER = (
    "Data", "Item", "Categoria", "Descrição", "Motivo", "Forma", "Tipo",
    "Parcela", "Parcela paga", "Valor", "Valor Total", "Soma final", "Dia da Semana",
)  # fmt: skip
FORMULA_COLUMNS = ("Tipo", "Valor Total", "Soma final", "Dia da Semana")
INPUT_COLUMNS = tuple(c for c in EXPECTED_HEADER if c not in FORMULA_COLUMNS)

CellValue = str | int | float | datetime | date | bool | None
_CYCLE_RE = re.compile(r"^\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})\s*$")


@dataclass(frozen=True)
class SheetRow:
    row_number: int
    cells: dict[str, CellValue]


@dataclass(frozen=True)
class SkippedRow:
    row_number: int
    reason: str


@dataclass(frozen=True)
class HistoryRead:
    rows: list[SheetRow]
    skipped: list[SkippedRow]


@dataclass(frozen=True)
class CycleResult:
    label: str
    start: date
    end: date
    income: CellValue
    expense: CellValue


@dataclass(frozen=True)
class LoadedWorkbook:
    sha256: str
    workbook: Workbook


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path) -> LoadedWorkbook:
    data = path.read_bytes()
    workbook = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    return LoadedWorkbook(hashlib.sha256(data).hexdigest(), workbook)


def read_history(workbook: Workbook) -> HistoryRead:
    """Read every row of the history table; blank and totals rows are reported, not hidden."""
    sheet = workbook[HISTORY_SHEET]
    if HISTORY_TABLE not in sheet.tables:
        raise ValueError(f"tabela {HISTORY_TABLE!r} não encontrada na aba {HISTORY_SHEET!r}")
    table = sheet.tables[HISTORY_TABLE]
    min_col, min_row, max_col, max_row = range_boundaries(table.ref)
    header = tuple(sheet.cell(min_row, c).value for c in range(min_col, max_col + 1))
    if header != EXPECTED_HEADER:
        raise ValueError(f"cabeçalho inesperado na linha {min_row}: {header}")
    totals_row = max_row if table.totalsRowCount else None
    rows: list[SheetRow] = []
    skipped: list[SkippedRow] = []
    for r in range(min_row + 1, max_row + 1):
        values = [sheet.cell(r, c).value for c in range(min_col, max_col + 1)]
        cells = dict(zip(EXPECTED_HEADER, values, strict=True))
        if r == totals_row:
            skipped.append(SkippedRow(r, "linha de totais da tabela"))
        elif all(cells[k] is None for k in INPUT_COLUMNS):
            skipped.append(SkippedRow(r, "linha vazia (só fórmulas pré-preenchidas)"))
        else:
            rows.append(SheetRow(r, cells))
    return HistoryRead(rows, skipped)


def encode_cell(value: CellValue) -> list[Any] | None:
    """Typed, lossless JSON form of a cell (floats keep their repr)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return ["datetime", value.isoformat()]
    if isinstance(value, date):
        return ["date", value.isoformat()]
    if isinstance(value, float):
        return ["float", repr(value)]
    return [type(value).__name__, value]


def read_budget(workbook: Workbook) -> list[tuple[str, CellValue]]:
    """Return (category, proposed value) pairs from the 'Budget Mensal' block, until TOTAL."""
    sheet = workbook[BUDGET_SHEET]
    anchor = _find_cell(sheet, "Categoria", right_neighbor="Valor proposto")
    row, col = anchor
    out: list[tuple[str, CellValue]] = []
    for r in range(row + 1, sheet.max_row + 1):
        name = sheet.cell(r, col).value
        if name is None or str(name).strip().upper() == "TOTAL":
            break
        out.append((str(name).strip(), sheet.cell(r, col + 1).value))
    return out


def read_cycle_results(workbook: Workbook) -> list[CycleResult]:
    """Return salary-cycle results (Ganho/Gasto) whose 'Datas' cell holds two full dates."""
    sheet = workbook[BUDGET_SHEET]
    row, col = _find_cell(sheet, "Datas")
    labels = {sheet.cell(r, col).value: r for r in range(row, row + 10)}
    if "Ganho" not in labels or "Gasto" not in labels:
        raise ValueError("bloco de resultados sem linhas 'Ganho'/'Gasto'")
    out: list[CycleResult] = []
    for c in range(col + 1, sheet.max_column + 1):
        match = _CYCLE_RE.match(str(sheet.cell(row, c).value or ""))
        if not match:
            continue
        start, end = (datetime.strptime(d, "%d/%m/%Y").date() for d in match.groups())
        out.append(
            CycleResult(
                label=str(sheet.cell(row - 1, c).value or ""),
                start=start,
                end=end,
                income=sheet.cell(labels["Ganho"], c).value,
                expense=sheet.cell(labels["Gasto"], c).value,
            )
        )
    return out


def _find_cell(sheet, value: str, right_neighbor: str | None = None) -> tuple[int, int]:
    for row in sheet.iter_rows():
        for cell in row:
            if cell.value != value:
                continue
            if (
                right_neighbor is None
                or sheet.cell(cell.row, cell.column + 1).value == right_neighbor
            ):
                return cell.row, cell.column
    raise ValueError(f"célula {value!r} não encontrada na aba {sheet.title!r}")
