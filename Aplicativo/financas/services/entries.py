"""Entries page logic: filter parsing, edit validation and Excel/CSV export (pure)."""

import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta

import openpyxl
from openpyxl.styles import Font

from financas.money import format_input, milli_to_decimal
from financas.services import validation

KIND_LABELS = {"income": "Ganho", "expense": "Gasto", "transfer": "Transferência"}
STATUSES = {"confirmed", "excluded", "all"}
EXPORT_HEADER = [
    "Data", "Item", "Categoria", "Descrição", "Motivo", "Forma", "Tipo",
    "Parcela", "Parcela paga", "Valor",
]  # fmt: skip


@dataclass(frozen=True)
class EntryFilter:
    NONE = "__none__"  # filter value meaning "empty field"

    start: str | None = None
    end: str | None = None
    category: str | None = None
    motive: str | None = None
    payment_method: str | None = None
    kind: str | None = None
    text: str | None = None
    status: str = "confirmed"


def month_bounds(today: date) -> tuple[str, str]:
    first = today.replace(day=1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return first.isoformat(), last.isoformat()


def parse_filter(args: dict[str, str], today: date) -> tuple[EntryFilter, list[str]]:
    """Read query-string filters. Missing period defaults to the current calendar month."""
    errors = []
    start, end = month_bounds(today) if "inicio" not in args and "fim" not in args else (None, None)
    for key in ("inicio", "fim"):
        raw = validation.clean(args.get(key))
        if raw:
            try:
                value = validation.parse_date(raw)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            start, end = (value, end) if key == "inicio" else (start, value)
    kind = args.get("tipo") or None
    if kind and kind not in KIND_LABELS:
        errors.append("tipo inválido")
        kind = None
    status = args.get("situacao") or "confirmed"
    if status not in STATUSES:
        errors.append("situação inválida")
        status = "confirmed"
    text = validation.clean(args.get("q"))
    return (
        EntryFilter(
            start=start,
            end=end,
            category=validation.clean(args.get("categoria")),
            motive=validation.clean(args.get("motivo")),
            payment_method=validation.clean(args.get("forma")),
            kind=kind,
            text=text[:100] if text else None,
            status=status,
        ),
        errors,
    )


def filter_args(f: EntryFilter) -> dict[str, str]:
    """Inverse of parse_filter, for links (pagination, export)."""
    pairs = {
        "inicio": f.start or "",
        "fim": f.end or "",
        "categoria": f.category,
        "motivo": f.motive,
        "forma": f.payment_method,
        "tipo": f.kind,
        "q": f.text,
        "situacao": f.status if f.status != "confirmed" else None,
    }
    return {k: v for k, v in pairs.items() if v is not None}


def validate_edit(form: dict[str, str]) -> tuple[dict, list[str]]:
    values, errors = validation.parse_entry_fields(form)
    values["status"] = "excluded" if form.get("status") == "excluded" else "confirmed"
    errors += validation.entry_rules(values)
    return values, errors


def form_values(entry) -> dict[str, str]:
    """Current entry as edit-form strings."""
    return {
        "date": entry["date"],
        "amount_milli": format_input(entry["amount_milli"]),
        "kind": entry["kind"],
        "status": entry["status"],
        "installment_number": str(entry["installment_number"] or ""),
        "installment_total": str(entry["installment_total"] or ""),
        **{k: entry[k] or "" for k in validation.TEXT_FIELDS},
    }


def _export_row(e) -> list:
    return [
        date.fromisoformat(e["date"]),
        e["item"],
        e["category"],
        e["description"],
        e["motive"],
        e["payment_method"],
        KIND_LABELS[e["kind"]],
        e["installment_total"],
        e["installment_number"],
        milli_to_decimal(e["amount_milli"]),
    ]


def build_xlsx(rows, summary) -> bytes:
    """New workbook: 'Lançamentos' in DADOS - GeG column order, plus a 'Resumo' sheet."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Lançamentos"
    ws.append(EXPORT_HEADER)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for e in rows:
        ws.append(_export_row(e))
        ws.cell(ws.max_row, 1).number_format = "dd/mm/yyyy"
        ws.cell(ws.max_row, 10).number_format = "#,##0.00"
    resume = wb.create_sheet("Resumo")
    resume.append(["Lançamentos", summary["count"]])
    for label, key in (("Ganhos", "income"), ("Gastos", "expense"), ("Transferências", "transfer")):
        resume.append([label, milli_to_decimal(summary[key])])
        resume.cell(resume.max_row, 2).number_format = "#,##0.00"
    resume.append(["Resultado", milli_to_decimal(summary["income"] + summary["expense"])])
    resume.cell(resume.max_row, 2).number_format = "#,##0.00"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_csv(rows) -> bytes:
    """Semicolon CSV with pt-BR numbers, UTF-8 with BOM (opens correctly in Excel)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(EXPORT_HEADER)
    for e in rows:
        values = _export_row(e)
        values[0] = values[0].strftime("%d/%m/%Y")
        values[9] = format_input(e["amount_milli"])
        writer.writerow(["" if v is None else v for v in values])
    return ("﻿" + buffer.getvalue()).encode("utf-8")
