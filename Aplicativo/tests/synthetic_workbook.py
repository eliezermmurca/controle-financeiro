"""Builds a small synthetic workbook shaped like the real one (no real data)."""

from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.worksheet.table import Table

from financas.parsers.master_sheet import EXPECTED_HEADER


def history_row(when, item, category, valor, forma="Crédito", motivo="Necessário"):
    tipo = "Ganho" if valor > 0 else "Gasto"
    return [when, item, category, "Desc", motivo, forma, tipo, 1, 1, valor, valor, 0, "x"]


DEFAULT_ROWS = [
    history_row(datetime(2025, 1, 6), "Empresa Exemplo", "Trabalho", 1000, "Transferência"),
    history_row(datetime(2025, 1, 6), "Empresa Exemplo", "Trabalho", 1000, "Transferência"),
    history_row(datetime(2025, 1, 10), "Mercado A", "Alimentação", -10.5),
    history_row(datetime(2025, 1, 11), "Loja B", "Vestuario", -38.615, "Pix"),
    history_row(datetime(2025, 2, 3), "Mercado A", None, -0.1),
    history_row(datetime(2025, 2, 4), "Mercado A", "Alimentação", -0.2),
    history_row(datetime(2099, 1, 1), "Assinatura C", "Lazer", -9.9),
]


def build(path: Path, rows: list[list] = DEFAULT_ROWS) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Avaliação"
    ws["B3"], ws["C3"] = "Categoria", "Valor proposto"
    for i, (name, value) in enumerate(
        [("Alimentação", -700), ("Higiênie", -55), ("Aluguel", 0), ("TOTAL", -755)], start=4
    ):
        ws.cell(i, 2, name)
        ws.cell(i, 3, value)
    ws["J3"], ws["I4"], ws["J4"] = "Janeiro", "Datas", "06/01/2025 - 05/02/2025"
    ws["K4"] = "06/02/2025 - "
    ws["I5"], ws["J5"], ws["I6"], ws["J6"] = "Ganho", 2000, "Gasto", -49.115

    hist = wb.create_sheet("DADOS - GeG")
    hist["B1"] = "Tabela de gastos e ganhos"
    for c, name in enumerate(EXPECTED_HEADER, start=2):
        hist.cell(2, c, name)
    for r, values in enumerate(rows, start=3):
        for c, value in enumerate(values, start=2):
            hist.cell(r, c, value)
    blank = 3 + len(rows)
    hist.cell(blank, 8, "Gasto")  # pre-filled formula columns only, like the real sheet
    hist.cell(blank, 14, "Sábado")
    totals = blank + 1
    hist.cell(totals, 2, "Total")
    table = Table(displayName="Gastos6", ref=f"B2:N{totals}", totalsRowCount=1)
    hist.add_table(table)
    wb.save(path)
    return path
