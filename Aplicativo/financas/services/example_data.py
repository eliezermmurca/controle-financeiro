"""Fictitious example data (no real data): ~14 months of entries, assets, a car and goals.

Loaded on the first start of a fresh install, from the "Dados" page, and by `financas.demo`.
"""

import random
import sqlite3
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from openpyxl.worksheet.table import Table

from financas.db import transaction
from financas.parsers.master_sheet import EXPECTED_HEADER
from financas.repositories import assets as asset_repo
from financas.services import patrimony, settings
from financas.services.migration import migrate_history

FLAG = "example_data"
WEEKDAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
SPENDING = [
    ("Mercado Bom Preço", "Alimentação", "Mercado", "Necessário", "Crédito", (180, 420)),
    ("Padaria Central", "Alimentação", "Padaria", "Necessário", "PIX", (12, 35)),
    ("Posto Avenida", "Transporte", "Gasolina", "Necessário", "Crédito", (90, 160)),
    ("Streaming Plus", "Lazer", "Assinatura", "Lazer", "Crédito", (39.9, 39.9)),
    ("Nuvem Fotos", "Internet", "Armazenamento", "Necessário", "Crédito", (9.9, 9.9)),
    ("Operadora Fibra", "Internet", "Internet", "Necessário", "Boleto", (99.9, 99.9)),
    ("Farmácia Saúde", "Saúde", "Remédios", "Saúde", "Débito", (25, 90)),
    ("Restaurante Sabor", "Lazer", "Jantar", "Lazer", "Crédito", (60, 150)),
    ("Loja de Roupas", "Vestuário", "Roupas", "Luxo", "Crédito", (80, 250)),
]
ASSETS = [
    ("Conta corrente", "Banco Digital", "cash", "Conta", 0, 1, 2_500_000),
    ("Reserva diária", "Banco Digital", "rdb", "Reserva", 1, 1, 12_000_000),
    ("CDB 2028", "Banco Médio", "cdb", "Renda fixa com prazo", 0, 0, 5_000_000),
    ("Tesouro IPCA+ 2035", "Tesouro Direto", "treasury", "Renda fixa com prazo", 0, 0, 4_000_000),
    ("Fundo de ações", "Corretora", "fund", "Renda variável", 0, 1, 3_000_000),
    ("Carro de exemplo", "", "vehicle", "Bens", 0, 0, 48_000_000),
]
GOALS = [  # name, icon, target, months from now, already saved, planned per month
    ("Viagem de férias", "✈️", 8_000_000, 10, 2_500_000, 600_000),
    ("Notebook novo", "💻", 6_000_000, 6, 1_000_000, 700_000),
]


def _rows(today: date, rng: random.Random) -> list[list]:
    rows = []
    month = (today.replace(day=1) - timedelta(days=400)).replace(day=1)
    while month <= today:
        salary_day = month.replace(day=5)
        if salary_day <= today:
            rows.append([datetime.combine(salary_day, datetime.min.time()), "Empresa Exemplo",
                         "Trabalho", "Salário Completo", "Trabalho", "Transferência", "Ganho",
                         1, 1, 5200, 5200, 0, WEEKDAYS[salary_day.weekday()]])  # fmt: skip
        for item, category, desc, motive, form, (low, high) in SPENDING:
            for _ in range(rng.choice([1, 1, 2]) if low > 30 and low != high else 1):
                day = month + timedelta(days=rng.randint(0, 27))
                if day > today:
                    continue
                value = -round(rng.uniform(low, high), 2)
                when = datetime.combine(day, datetime.min.time())
                weekday = WEEKDAYS[day.weekday()]
                rows.append(
                    [
                        when,
                        item,
                        category,
                        desc,
                        motive,
                        form,
                        "Gasto",
                        1,
                        1,
                        value,
                        value,
                        0,
                        weekday,
                    ]
                )
        month = (month + timedelta(days=32)).replace(day=1)
    return sorted(rows, key=lambda r: r[0])


def _workbook(path: Path, rows: list[list]) -> Path:
    wb = openpyxl.Workbook()
    budget = wb.active
    budget.title = "Avaliação"
    budget["B3"], budget["C3"] = "Categoria", "Valor proposto"
    limits = [("Alimentação", -800), ("Transporte", -400), ("Lazer", -350), ("Saúde", -150)]
    for i, (name, value) in enumerate([*limits, ("TOTAL", -1700)], start=4):
        budget.cell(i, 2, name)
        budget.cell(i, 3, value)
    sheet = wb.create_sheet("DADOS - GeG")
    for c, name in enumerate(EXPECTED_HEADER, start=2):
        sheet.cell(2, c, name)
    for r, values in enumerate(rows, start=3):
        for c, value in enumerate(values, start=2):
            sheet.cell(r, c, value)
    last = 2 + len(rows)
    sheet.add_table(Table(displayName="Gastos6", ref=f"B2:N{last}"))
    wb.save(path)
    return path


def populate(conn: sqlite3.Connection, backups_dir: Path, today: date) -> None:
    """Fill an empty, migrated database with fictitious data (≈14 months)."""
    rng = random.Random(42)
    with tempfile.TemporaryDirectory() as tmp:
        sheet = _workbook(Path(tmp) / "exemplo.xlsx", _rows(today, rng))
        migrate_history(conn, sheet, backups_dir, datetime.now())
    settings.save(
        conn,
        {"user_name": "Ana", "reserve_goal": "15.000", "savings_goal": "800",
         "ret_current_age": "30", "ret_target_age": "55", "ret_target_income": "6.000",
         "ret_contribution": "1.200", "buy_installment": "1.100", "buy_down_payment": "10.000",
         "buy_insurance": "2.400", "buy_ipva": "1.800", "buy_fuel": "350",
         "buy_maintenance": "150"},
        datetime.now(),
    )  # fmt: skip
    start = (today.replace(day=1) - timedelta(days=180)).replace(day=1)
    with transaction(conn):
        for name, inst, kind, cls, reserve, daily, balance in ASSETS:
            values = {
                "name": name, "institution": inst, "kind": kind, "asset_class": cls,
                "is_reserve": reserve, "daily_liquidity": daily, "maturity_date": None,
                "rate_note": None, "quantity": None, "cost_basis_milli": balance,
                "opened_on": None, "active": 1, "notes": None,
            }  # fmt: skip
            if name == "CDB 2028":
                values["maturity_date"] = f"{today.year + 2}-06-15"
            asset_id = asset_repo.insert_asset(conn, values)
            month, value = start, balance
            while month <= today:
                end = min((month + timedelta(days=32)).replace(day=1) - timedelta(days=1), today)
                if kind == "vehicle":
                    growth = 0.993  # cars lose value
                elif kind == "fund":
                    growth = 1 + rng.uniform(-0.03, 0.04)
                else:
                    growth = 1.0085
                value = int(value * growth)
                asset_repo.upsert_snapshot(conn, asset_id, end.isoformat(), value, "exemplo")
                month = end + timedelta(days=1)
        conn.execute("INSERT OR IGNORE INTO self_alias (name) VALUES ('Ana Exemplo')")
        stamp = datetime.now().isoformat(timespec="seconds")
        for name, icon, target, months, saved, plan in GOALS:
            target_date = (today.replace(day=1) + timedelta(days=31 * months)).replace(day=1)
            conn.execute(
                "INSERT INTO goal (name, icon, target_milli, target_date, saved_milli, "
                "monthly_plan_milli, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, icon, target, target_date.isoformat(), saved, plan, stamp),
            )
        conn.execute(
            "INSERT INTO setting (key, value, updated_at) VALUES (?, '1', ?) "
            "ON CONFLICT (key) DO UPDATE SET value = '1'",
            (FLAG, stamp),
        )
    patrimony.auto_link(conn)


def is_loaded(conn: sqlite3.Connection) -> bool:
    """True while the database holds the example data (cleared by a full reset)."""
    return conn.execute("SELECT 1 FROM setting WHERE key = ?", (FLAG,)).fetchone() is not None
