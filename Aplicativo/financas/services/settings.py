"""User settings with typed parsing. Defaults are neutral; personal values live only in the DB."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from financas.db import transaction
from financas.money import format_input, parse_brl


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str  # "text", "money", "percent", "int"
    default: str


FIELDS = [
    Field("user_name", "Seu nome (saudação)", "text", ""),
    Field("cycle_fallback_day", "Dia de início do ciclo, se não houver salário", "int", "6"),
    Field("reserve_goal", "Meta da reserva de emergência", "money", "0"),
    Field("savings_goal", "Meta de economia por mês", "money", "0"),
    Field("ret_current_age", "Idade atual", "int", "30"),
    Field("ret_target_age", "Idade para se aposentar", "int", "50"),
    Field("ret_target_income", "Renda desejada por mês (em dinheiro de hoje)", "money", "0"),
    Field("ret_contribution", "Aporte mensal", "money", "0"),
    Field("ret_contribution_growth", "Aumento do aporte por ano", "percent", "0"),
    Field("ret_real_return", "Rendimento real por ano (acima da inflação)", "percent", "0.045"),
    Field("ret_withdrawal_rate", "Taxa de retirada segura por ano", "percent", "0.04"),
    Field("buy_down_payment", "Entrada", "money", "0"),
    Field("buy_installment", "Parcela mensal", "money", "0"),
    Field("buy_ipva", "IPVA por ano", "money", "0"),
    Field("buy_insurance", "Seguro por ano", "money", "0"),
    Field("buy_maintenance", "Manutenção por mês", "money", "0"),
    Field("buy_fuel", "Combustível por mês", "money", "0"),
]
BY_KEY = {f.key: f for f in FIELDS}


def parse_value(field: Field, text: str) -> str:
    """User text → canonical stored text. Raises ValueError with a pt-BR message."""
    text = (text or "").strip()
    if field.kind == "text":
        return text[:80]
    if field.kind == "money":
        value = parse_brl(text or "0")
        if value < 0:
            raise ValueError(f"{field.label}: não pode ser negativo")
        return str(value)
    if field.kind == "int":
        if not text.isdigit():
            raise ValueError(f"{field.label}: número inteiro")
        return str(int(text))
    try:
        percent = Decimal((text or "0").replace("%", "").replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(f"{field.label}: percentual inválido") from exc
    if not percent.is_finite() or not -100 < percent < 100:
        raise ValueError(f"{field.label}: percentual inválido")
    return str(percent / 100)


def display_value(field: Field, stored: str) -> str:
    if field.kind == "money":
        return format_input(int(stored))
    if field.kind == "percent":
        return format((Decimal(stored) * 100).normalize(), "f").replace(".", ",")
    return stored


def load(conn: sqlite3.Connection) -> dict[str, str]:
    stored = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM setting")}
    return {f.key: stored.get(f.key, f.default) for f in FIELDS}


def typed(values: dict[str, str]) -> dict:
    out: dict = {}
    for f in FIELDS:
        raw = values[f.key]
        if f.kind == "money" or f.kind == "int":
            out[f.key] = int(raw)
        elif f.kind == "percent":
            out[f.key] = Decimal(raw)
        else:
            out[f.key] = raw
    return out


def save(conn: sqlite3.Connection, form: dict[str, str], now: datetime) -> list[str]:
    """Validate and store the submitted fields (unknown keys are ignored). All-or-nothing."""
    parsed, errors = {}, []
    for key, text in form.items():
        field = BY_KEY.get(key)
        if field is None:
            continue
        try:
            parsed[key] = parse_value(field, text)
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        return errors
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        conn.executemany(
            "INSERT INTO setting (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            [(k, v, stamp) for k, v in parsed.items()],
        )
    return []
