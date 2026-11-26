"""Net worth: overview, monthly balances, transfer links, seed and asset editing."""

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from financas.db import backup, transaction
from financas.money import parse_brl
from financas.parsers.assets_seed import read_seed
from financas.repositories import assets as repo
from financas.services import market, validation
from financas.services.yields import Period, passive_income_by_month, periods

KINDS = {
    "cash": "Conta", "rdb": "RDB/Caixinha", "cdb": "CDB/Cofrinho", "fund": "Fundo",
    "lca": "LCA", "treasury": "Tesouro Direto", "stock": "Ação", "crypto": "Cripto",
    "other": "Outro", "vehicle": "Veículo", "real_estate": "Imóvel", "good": "Outro bem",
}  # fmt: skip
CLASSES = ["Conta", "Reserva", "Renda fixa com prazo", "Renda variável", "Cripto", "Bens"]
GOODS = {"vehicle", "real_estate", "good"}
NO_YIELD = GOODS | {"cash"}  # balances change, but that is not investment income


@dataclass(frozen=True)
class Benchmark:
    cdi: Decimal | None
    ipca: Decimal | None
    share_of_cdi: Decimal | None  # asset rate ÷ CDI over the same interval


def _benchmark(conn: sqlite3.Connection, p: Period) -> Benchmark:
    cdi = market.cdi_return(conn, p.start_date, p.end_date)
    share = p.rate / cdi if cdi and p.rate is not None and cdi > 0 else None
    return Benchmark(cdi, market.ipca_return(conn, p.start_date, p.end_date), share)


@dataclass
class AssetView:
    row: sqlite3.Row
    balance_milli: int | None
    balance_date: date | None
    periods: list[Period] = field(default_factory=list)
    share: float = 0.0
    benchmarks: list[Benchmark] = field(default_factory=list)

    @property
    def profit_milli(self) -> int | None:
        cost = self.row["cost_basis_milli"]
        if cost is None or self.balance_milli is None:
            return None
        return self.balance_milli - cost


@dataclass
class Overview:
    assets: list[AssetView]
    total_milli: int
    reserve_milli: int
    by_class: dict[str, int]
    maturities: list[AssetView]
    passive_income: dict[str, int]
    unlinked: list[sqlite3.Row]
    stale: list[AssetView]
    goods_milli: int = 0

    @property
    def financial_milli(self) -> int:
        """Net worth without physical goods (money and investments only)."""
        return self.total_milli - self.goods_milli


def build_overview(conn: sqlite3.Connection, today: date) -> Overview:
    snaps = repo.snapshots(conn)
    flows = repo.flows(conn)
    views = []
    for row in repo.list_assets(conn, active_only=True):
        history = snaps.get(row["id"], [])
        last = history[-1] if history else None
        view = AssetView(row, last.balance_milli if last else None, last.date if last else None)
        if row["kind"] not in NO_YIELD:
            view.periods = periods(history, flows.get(row["id"], []))
            view.benchmarks = [_benchmark(conn, p) for p in view.periods]
        views.append(view)
    total = sum(v.balance_milli or 0 for v in views)
    by_class: dict[str, int] = {c: 0 for c in CLASSES}
    for v in views:
        v.share = (v.balance_milli or 0) / total if total else 0.0
        by_class[v.row["asset_class"]] += v.balance_milli or 0
    passive = passive_income_by_month({v.row["id"]: v.periods for v in views})
    return Overview(
        assets=views,
        total_milli=total,
        reserve_milli=sum(v.balance_milli or 0 for v in views if v.row["is_reserve"]),
        by_class={k: v for k, v in by_class.items() if v},
        maturities=sorted(
            (v for v in views if v.row["maturity_date"]), key=lambda v: v.row["maturity_date"]
        ),
        passive_income=passive,
        unlinked=repo.unlinked_transfers(conn),
        stale=[
            v for v in views
            if v.row["kind"] not in GOODS
            and (v.balance_date is None or (today - v.balance_date).days > 40)
        ],
        goods_milli=sum(v.balance_milli or 0 for v in views if v.row["kind"] in GOODS),
    )  # fmt: skip


# ------------------------------------------------------------------ monthly balances
def save_snapshots(
    conn: sqlite3.Connection, when_text: str, balances: dict[int, str], now: datetime
) -> list[str]:
    """Store one balance per asset for a date. Blank inputs are skipped; all-or-nothing."""
    errors: list[str] = []
    try:
        when = validation.parse_date(when_text)
    except ValueError as exc:
        return [str(exc)]
    known = {a["id"]: a["name"] for a in repo.list_assets(conn)}
    parsed: dict[int, int] = {}
    for asset_id, text in balances.items():
        if asset_id not in known:
            errors.append(f"ativo {asset_id} não existe")
        elif text.strip():
            try:
                value = parse_brl(text)
                if value < 0:
                    raise ValueError("saldo não pode ser negativo")
                parsed[asset_id] = value
            except ValueError as exc:
                errors.append(f"{known[asset_id]}: {exc}")
    if errors:
        return errors
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        for asset_id, value in parsed.items():
            repo.upsert_snapshot(conn, asset_id, when, value, stamp)
    return []


# ------------------------------------------------------------------ links
def link(conn: sqlite3.Connection, entry_id: int, asset_id: int | None, remember: bool) -> None:
    with transaction(conn):
        if asset_id is not None and repo.get_asset(conn, asset_id) is None:
            raise ValueError("ativo inexistente")
        if not repo.link_entry(conn, entry_id, asset_id):
            raise ValueError("só transferências podem ser ligadas a um ativo")
        if remember and asset_id is not None:
            item = conn.execute("SELECT item FROM entry WHERE id = ?", (entry_id,)).fetchone()[0]
            repo.add_alias(conn, item, asset_id)
            repo.auto_link(conn)


def auto_link(conn: sqlite3.Connection) -> int:
    with transaction(conn):
        return repo.auto_link(conn)


# ------------------------------------------------------------------ seed and edit
def seed_assets(conn: sqlite3.Connection, path: Path, backups_dir: Path, now: datetime) -> int:
    """Load starting positions from the local seed file, only into an empty asset table."""
    if repo.count_assets(conn):
        return 0
    seeds = read_seed(path)
    for s in seeds:
        _check(s.values)
    backup(conn, backups_dir, "seed")
    stamp = now.isoformat(timespec="seconds")
    with transaction(conn):
        for s in seeds:
            asset_id = repo.insert_asset(conn, s.values)
            repo.upsert_snapshot(conn, asset_id, s.balance_date, s.balance_milli, stamp)
            for alias in s.aliases:
                repo.add_alias(conn, alias, asset_id)
        repo.auto_link(conn)
    return len(seeds)


def _check(values: dict) -> None:
    if values["kind"] not in KINDS:
        raise ValueError(f"{values['name']}: tipo inválido {values['kind']!r}")
    if values["asset_class"] not in CLASSES:
        raise ValueError(f"{values['name']}: classe inválida {values['asset_class']!r}")
    if (values["kind"] in GOODS) != (values["asset_class"] == "Bens"):
        raise ValueError(f"{values['name']}: veículo, imóvel e outros bens ficam na classe Bens")


def parse_asset_form(form: dict[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    values = {
        "name": validation.clean(form.get("name")),
        "institution": validation.clean(form.get("institution")) or "",
        "kind": form.get("kind", ""),
        "asset_class": form.get("asset_class", ""),
        "is_reserve": 1 if form.get("is_reserve") else 0,
        "daily_liquidity": 1 if form.get("daily_liquidity") else 0,
        "rate_note": validation.clean(form.get("rate_note")),
        "quantity": validation.clean(form.get("quantity")),
        "notes": validation.clean(form.get("notes")),
        "active": 0 if form.get("inactive") else 1,
        "maturity_date": None,
        "opened_on": None,
        "cost_basis_milli": None,
    }
    if not values["name"]:
        errors.append("Nome é obrigatório")
    for key, parse in (
        ("maturity_date", validation.parse_date),
        ("opened_on", validation.parse_date),
        ("cost_basis_milli", parse_brl),
    ):
        text = validation.clean(form.get(key))
        if text:
            try:
                values[key] = parse(text)
            except ValueError as exc:
                errors.append(str(exc))
    if values["kind"] in GOODS:  # goods are never emergency reserve nor liquid
        values.update(asset_class="Bens", is_reserve=0, daily_liquidity=0)
    try:
        _check(values)
    except ValueError as exc:
        errors.append(str(exc))
    if values["cost_basis_milli"] is not None and values["cost_basis_milli"] < 0:
        errors.append("custo não pode ser negativo")
    return values, errors


def save_asset(conn: sqlite3.Connection, asset_id: int | None, form: dict[str, str]) -> list[str]:
    values, errors = parse_asset_form(form)
    if errors:
        return errors
    try:
        with transaction(conn):
            if asset_id is None:
                repo.insert_asset(conn, values)
            else:
                repo.update_asset(conn, asset_id, values)
            repo.auto_link(conn)
    except sqlite3.IntegrityError:
        return ["já existe um ativo com esse nome"]
    return []


# ------------------------------------------------------------------ net worth over time
def _total_at(snaps: dict, when: date) -> tuple[int, dict[int, int]]:
    by_asset = {}
    for asset_id, history in snaps.items():
        known = [s for s in history if s.date <= when]
        if known:
            by_asset[asset_id] = known[-1].balance_milli
    return sum(by_asset.values()), by_asset


def net_worth_at(conn: sqlite3.Connection, when: date) -> int | None:
    """Sum of each active asset's latest balance on or before `when` (None if no data)."""
    active = {a["id"] for a in repo.list_assets(conn, active_only=True)}
    snaps = {k: v for k, v in repo.snapshots(conn).items() if k in active}
    total, by_asset = _total_at(snaps, when)
    return total if by_asset else None


def net_worth_by_month(conn: sqlite3.Connection, today: date) -> list[tuple[str, dict[str, int]]]:
    """Month-end net worth by asset class, from the first snapshot month to today."""
    assets = {a["id"]: a for a in repo.list_assets(conn, active_only=True)}
    snaps = {k: v for k, v in repo.snapshots(conn).items() if k in assets}
    first = min((h[0].date for h in snaps.values() if h), default=None)
    out: list[tuple[str, dict[str, int]]] = []
    if first is None:
        return out
    cursor = first.replace(day=1)
    while cursor <= today:
        nxt = (cursor + timedelta(days=32)).replace(day=1)
        month_end = min(nxt - timedelta(days=1), today)
        _, by_asset = _total_at(snaps, month_end)
        by_class: dict[str, int] = {}
        for asset_id, value in by_asset.items():
            cls = assets[asset_id]["asset_class"]
            by_class[cls] = by_class.get(cls, 0) + value
        out.append((cursor.strftime("%m/%Y"), by_class))
        cursor = nxt
    return out


def charts(conn: sqlite3.Connection, overview: Overview, today: date) -> dict:
    """Chart data for the patrimony page (reais as float, display only)."""
    worth = net_worth_by_month(conn, today)
    reais = lambda milli: round(milli / 1000, 2)  # noqa: E731
    return {
        "allocation": [{"name": k, "value": reais(v)} for k, v in overview.by_class.items()],
        "profit": [
            {"name": v.row["name"], "value": reais(v.profit_milli)}
            for v in overview.assets
            if v.profit_milli is not None
        ],
        "net_worth": {
            "months": [m for m, _ in worth],
            "classes": sorted({c for _, by in worth for c in by}),
            "values": [{c: reais(x) for c, x in by.items()} for _, by in worth],
        },
        "passive": [
            {"name": f"{k[5:]}/{k[:4]}", "value": reais(v)}
            for k, v in overview.passive_income.items()
        ],
    }
