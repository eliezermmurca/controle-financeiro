"""Pure transformation of spreadsheet history rows into treated entries plus review issues."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from financas.money import to_milli
from financas.parsers.master_sheet import CellValue, SheetRow

Mappings = dict[tuple[str, str], str]

_TEXT_FIELDS = {
    "category": "Categoria",
    "description": "Descrição",
    "motive": "Motivo",
    "payment_method": "Forma",
}
_MAPPED_FIELDS = ("category", "motive", "payment_method")
_FIELD_LABELS = {"category": "Categoria", "motive": "Motivo", "payment_method": "Forma"}


@dataclass(frozen=True)
class EntryDraft:
    row_number: int
    date: str
    item: str
    category: str | None
    description: str | None
    motive: str | None
    payment_method: str | None
    kind: str
    installment_number: int | None
    installment_total: int | None
    amount_milli: int


@dataclass(frozen=True)
class Issue:
    kind: str
    row_number: int | None
    detail: str
    group_key: str | None = None


def _text(value: CellValue) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _iso_date(value: CellValue) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise ValueError(f"data inválida: {value!r}")


def _installments(cells: dict[str, CellValue]) -> tuple[int | None, int | None, str | None]:
    total, paid = cells["Parcela"], cells["Parcela paga"]
    if total is None and paid is None:
        return None, None, None
    if (
        isinstance(total, int)
        and isinstance(paid, int)
        and not isinstance(total, bool)
        and 1 <= paid <= total
    ):
        return paid, total, None
    return None, None, f"parcela inválida: {paid!r}/{total!r}"


def to_entry(row: SheetRow, mappings: Mappings) -> tuple[EntryDraft | None, list[Issue]]:
    """Convert one sheet row. Unconvertible rows return None and a 'rejected_row' issue."""
    n, cells = row.row_number, row.cells
    try:
        iso_date = _iso_date(cells["Data"])
        amount = to_milli(cells["Valor"])
        item = _text(cells["Item"])
        if item is None:
            raise ValueError("item vazio")
    except ValueError as exc:
        return None, [Issue("rejected_row", n, f"linha {n} rejeitada: {exc}")]

    issues: list[Issue] = []
    fields: dict[str, str | None] = {}
    for field, column in _TEXT_FIELDS.items():
        original = _text(cells[column])
        value = original
        if field in _MAPPED_FIELDS and original is not None:
            value = mappings.get((field, original), original)
            if value != original:
                issues.append(
                    Issue(
                        "name_variant",
                        n,
                        f"{_FIELD_LABELS[field]} '{original}' normalizado para '{value}'",
                        f"{field}:{original}",
                    )
                )
        if value is None:
            issues.append(Issue(f"missing_{field}", n, f"linha {n}: {column} vazio"))
        fields[field] = value

    kind = "income" if amount > 0 else "expense"
    expected_tipo = "Ganho" if kind == "income" else "Gasto"
    if _text(cells["Tipo"]) != expected_tipo:
        issues.append(
            Issue("tipo_mismatch", n, f"linha {n}: Tipo '{cells['Tipo']}' com valor {amount}")
        )
    if amount % 10:
        issues.append(Issue("sub_cent_value", n, f"linha {n}: valor com 3 casas decimais"))
    number, total, problem = _installments(cells)
    if problem:
        issues.append(Issue("invalid_installment", n, f"linha {n}: {problem}"))

    entry = EntryDraft(
        row_number=n,
        date=iso_date,
        item=item,
        kind=kind,
        installment_number=number,
        installment_total=total,
        amount_milli=amount,
        **fields,
    )
    return entry, issues


def find_exact_duplicates(drafts: list[EntryDraft]) -> list[list[int]]:
    """Groups of row numbers sharing date, item, description, value and payment method."""
    groups: dict[tuple, list[int]] = defaultdict(list)
    for d in drafts:
        key = (d.date, d.item, d.description, d.amount_milli, d.payment_method)
        groups[key].append(d.row_number)
    return [rows for rows in groups.values() if len(rows) > 1]
