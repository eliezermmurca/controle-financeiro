"""Compare sheet totals (raw layer, by the sheet's own Tipo) with treated entries."""

from collections import defaultdict
from dataclasses import dataclass

from financas.money import to_milli

Totals = dict[str, tuple[int, int]]  # month -> (income_milli, expense_milli)


@dataclass(frozen=True)
class MonthDiff:
    month: str
    sheet_income: int
    app_income: int
    sheet_expense: int
    app_expense: int

    @property
    def income_diff(self) -> int:
        return self.app_income - self.sheet_income

    @property
    def expense_diff(self) -> int:
        return self.app_expense - self.sheet_expense

    @property
    def ok(self) -> bool:
        return self.income_diff == 0 and self.expense_diff == 0


def decode_cell(cell: list | None):
    """Inverse of master_sheet.encode_cell for the types reconciliation needs."""
    if cell is None:
        return None
    return cell[1]  # floats stay as repr strings so Decimal conversion is exact


def sheet_totals(raw_rows: list[dict]) -> tuple[Totals, list[str]]:
    """Sum Valor per calendar month split by the sheet's Tipo. Returns totals and problems."""
    acc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    problems: list[str] = []
    for raw in raw_rows:
        n, cells = raw["row_number"], raw["cells"]
        data, tipo, valor = (decode_cell(cells.get(k)) for k in ("Data", "Tipo", "Valor"))
        if not isinstance(data, str) or len(data) < 7 or tipo not in ("Ganho", "Gasto"):
            problems.append(f"linha {n}: Data/Tipo ilegível ({data!r}, {tipo!r})")
            continue
        try:
            amount = to_milli(valor)
        except ValueError as exc:
            problems.append(f"linha {n}: {exc}")
            continue
        acc[data[:7]][0 if tipo == "Ganho" else 1] += amount
    return {m: (v[0], v[1]) for m, v in acc.items()}, problems


def compare(sheet: Totals, app: Totals) -> list[MonthDiff]:
    months = sorted(set(sheet) | set(app))
    return [MonthDiff(m, *_pair(sheet.get(m), app.get(m))) for m in months]


def _pair(sheet: tuple[int, int] | None, app: tuple[int, int] | None) -> tuple[int, ...]:
    s_inc, s_exp = sheet or (0, 0)
    a_inc, a_exp = app or (0, 0)
    return s_inc, a_inc, s_exp, a_exp
