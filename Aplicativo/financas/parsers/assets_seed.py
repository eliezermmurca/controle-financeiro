"""Local seed file with the starting positions (private, kept in the gitignored data folder).

Semicolon CSV, UTF-8. Header:
nome;instituicao;tipo;classe;reserva;liquidez_diaria;vencimento;taxa;quantidade;custo;saldo;data_saldo;apelidos
Money in pt-BR format, dates dd/mm/aaaa, booleans sim/não, aliases separated by '|'.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from financas.money import parse_brl
from financas.services.validation import clean, parse_date

HEADER = [
    "nome", "instituicao", "tipo", "classe", "reserva", "liquidez_diaria", "vencimento",
    "taxa", "quantidade", "custo", "saldo", "data_saldo", "apelidos",
]  # fmt: skip


@dataclass(frozen=True)
class SeedAsset:
    values: dict
    balance_milli: int
    balance_date: str
    aliases: list[str]


def _bool(text: str, field: str) -> int:
    value = text.strip().lower()
    if value in ("sim", "s", "1"):
        return 1
    if value in ("não", "nao", "n", "0", ""):
        return 0
    raise ValueError(f"{field}: use sim ou não")


def read_seed(path: Path) -> list[SeedAsset]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=";")
        if next(reader, None) != HEADER:
            raise ValueError(f"{path.name}: cabeçalho inesperado")
        out, errors = [], []
        for number, row in enumerate(reader, start=2):
            try:
                out.append(_parse(dict(zip(HEADER, row, strict=True))))
            except ValueError as exc:
                errors.append(f"linha {number}: {exc}")
    if errors:
        raise ValueError(f"{path.name}: " + "; ".join(errors))
    return out


def _parse(r: dict[str, str]) -> SeedAsset:
    cost = clean(r["custo"])
    maturity = clean(r["vencimento"])
    values = {
        "name": clean(r["nome"]),
        "institution": clean(r["instituicao"]) or "",
        "kind": r["tipo"].strip(),
        "asset_class": r["classe"].strip(),
        "is_reserve": _bool(r["reserva"], "reserva"),
        "daily_liquidity": _bool(r["liquidez_diaria"], "liquidez_diaria"),
        "maturity_date": parse_date(maturity) if maturity else None,
        "rate_note": clean(r["taxa"]),
        "quantity": clean(r["quantidade"]),
        "cost_basis_milli": parse_brl(cost) if cost else None,
        "opened_on": None,
        "active": 1,
        "notes": None,
    }
    if not values["name"]:
        raise ValueError("nome vazio")
    aliases = [a.strip() for a in r["apelidos"].split("|") if a.strip()]
    return SeedAsset(values, parse_brl(r["saldo"]), parse_date(r["data_saldo"]), aliases)
