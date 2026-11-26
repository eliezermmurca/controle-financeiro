"""Parser for the legacy categorization rules file (semicolon-separated, UTF-8 with BOM)."""

import csv
from dataclasses import dataclass
from pathlib import Path

EXPECTED_HEADER = ["chave", "Item", "Categoria", "Descrição", "Motivo", "Forma"]


@dataclass(frozen=True)
class RuleRow:
    line_number: int
    key: str
    item: str
    category: str | None
    description: str | None
    motive: str | None
    payment_method: str | None


def read_rules(path: Path) -> list[RuleRow]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=";")
        header = next(reader, None)
        if header != EXPECTED_HEADER:
            raise ValueError(f"{path.name}: cabeçalho inesperado {header}")
        rows = []
        for line_number, values in enumerate(reader, start=2):
            if not any(v.strip() for v in values):
                continue
            if len(values) != len(EXPECTED_HEADER):
                raise ValueError(f"{path.name}, linha {line_number}: {len(values)} colunas")
            key, item, *rest = (v.strip() for v in values)
            if not key or not item:
                raise ValueError(f"{path.name}, linha {line_number}: chave ou item vazio")
            rows.append(RuleRow(line_number, key, item, *(v or None for v in rest)))
    return rows
