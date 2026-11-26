"""Builds the 'Qualidade dos dados' report from report queries."""

import sqlite3
from collections import Counter
from dataclasses import dataclass, field

from financas.repositories import reports
from financas.services.reconciliation import MonthDiff, compare, sheet_totals

ALERT_LABELS = {
    "exact_duplicate": ("Possíveis duplicatas", "Linhas idênticas (data, item, valor, forma). "
                        "Nada foi apagado: confirme quais excluir."),
    "rejected_row": ("Linhas rejeitadas", "Não convertidas; ficaram só na camada bruta."),
    "missing_category": ("Sem categoria", "Lançamentos para revisar."),
    "missing_motive": ("Sem motivo", "Lançamentos para revisar."),
    "missing_description": ("Sem descrição", "Lançamentos para revisar."),
    "missing_payment_method": ("Sem forma de pagamento", "Lançamentos para revisar."),
    "tipo_mismatch": ("Tipo diferente do sinal", "O Tipo não bate com o sinal do valor."),
    "invalid_installment": ("Parcela inválida", "Parcela paga maior que o total ou vazia."),
    "sub_cent_value": ("Valores com 3 casas decimais", "Guardados exatos; exibidos com 2 casas."),
    "name_variant": ("Variações de nome", "Normalizadas no tratado; original na bruta."),
    "skipped_row": ("Linhas ignoradas", "Linhas vazias ou de totais da tabela."),
}  # fmt: skip


@dataclass
class AlertGroup:
    kind: str
    title: str
    hint: str
    rows: list[sqlite3.Row] = field(default_factory=list)
    variants: Counter = field(default_factory=Counter)

    @property
    def count(self) -> int:
        return len(self.rows)


@dataclass
class QualityReport:
    counts: dict[str, int]
    months: list[MonthDiff]
    problems: list[str]
    groups: list[AlertGroup]
    future: list[sqlite3.Row]

    @property
    def months_ok(self) -> int:
        return sum(1 for m in self.months if m.ok)


def build_report(conn: sqlite3.Connection, today: str) -> QualityReport:
    batch = reports.history_batch_id(conn)
    months, problems = [], []
    if batch is not None:
        totals, problems = sheet_totals(reports.raw_history_rows(conn, batch))
        months = compare(totals, reports.entry_monthly_totals(conn, batch))
    groups: dict[str, AlertGroup] = {}
    for row in reports.open_alerts(conn):
        title, hint = ALERT_LABELS.get(row["kind"], (row["kind"], ""))
        group = groups.setdefault(row["kind"], AlertGroup(row["kind"], title, hint))
        group.rows.append(row)
        if row["kind"] == "name_variant":
            group.variants[row["detail"]] += 1
    order = list(ALERT_LABELS)
    ordered = sorted(groups.values(), key=lambda g: order.index(g.kind) if g.kind in order else 99)
    return QualityReport(
        reports.counts(conn), months, problems, ordered, reports.future_entries(conn, today)
    )
