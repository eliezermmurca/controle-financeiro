"""User goals: CRUD, progress and the monthly saving each one needs."""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from financas.db import transaction
from financas.money import parse_brl
from financas.repositories import assets as asset_repo
from financas.services import calculators, validation

FIELDS = ("name", "icon", "target_milli", "target_date", "saved_milli", "asset_id",
          "monthly_plan_milli", "notes")  # fmt: skip


@dataclass
class GoalView:
    row: sqlite3.Row
    current_milli: int
    months_left: int | None
    needed_milli: int | None  # monthly saving needed to hit the date
    eta_months: int | None  # months to reach it at the planned monthly saving

    @property
    def progress(self) -> float:
        return min(self.current_milli / self.row["target_milli"], 1.0)

    @property
    def on_track(self) -> bool | None:
        if self.needed_milli is None:
            return None
        return self.row["monthly_plan_milli"] >= self.needed_milli


def _months_between(today: date, target: date) -> int:
    return max((target.year - today.year) * 12 + target.month - today.month, 0)


def list_goals(conn: sqlite3.Connection, today: date, rate: Decimal | None) -> list[GoalView]:
    balances = {
        asset_id: history[-1].balance_milli
        for asset_id, history in asset_repo.snapshots(conn).items()
        if history
    }
    views = []
    for row in conn.execute("SELECT * FROM goal ORDER BY done_at IS NOT NULL, target_date, id"):
        current = balances.get(row["asset_id"], 0) if row["asset_id"] else row["saved_milli"]
        months = None
        needed = None
        if row["target_date"]:
            months = _months_between(today, date.fromisoformat(row["target_date"]))
            needed = calculators.required_monthly(row["target_milli"], current, months, rate)
        eta = calculators.months_to_save(
            row["target_milli"], current, row["monthly_plan_milli"], rate
        )
        views.append(GoalView(row, current, months, needed, eta))
    return views


def parse_form(form: dict[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    values: dict = {
        "name": validation.clean(form.get("name")),
        "icon": (validation.clean(form.get("icon")) or "🎯")[:4],
        "notes": validation.clean(form.get("notes")),
        "target_date": None,
        "asset_id": None,
    }
    if not values["name"]:
        errors.append("Dê um nome para a meta")
    for key, required in (
        ("target_milli", True),
        ("saved_milli", False),
        ("monthly_plan_milli", False),
    ):
        text = validation.clean(form.get(key))
        try:
            values[key] = parse_brl(text) if text else (None if required else 0)
        except ValueError as exc:
            errors.append(str(exc))
            values[key] = 0
    if not values["target_milli"] or values["target_milli"] <= 0:
        errors.append("O valor da meta precisa ser maior que zero")
    if any(values[k] < 0 for k in ("saved_milli", "monthly_plan_milli")):
        errors.append("Valores não podem ser negativos")
    if validation.clean(form.get("target_date")):
        try:
            values["target_date"] = validation.parse_date(form["target_date"])
        except ValueError as exc:
            errors.append(str(exc))
    if (form.get("asset_id") or "").isdigit():
        values["asset_id"] = int(form["asset_id"])
    return values, errors


def save(
    conn: sqlite3.Connection, goal_id: int | None, form: dict[str, str], now: datetime
) -> list[str]:
    values, errors = parse_form(form)
    if errors:
        return errors
    if values["asset_id"] is not None and asset_repo.get_asset(conn, values["asset_id"]) is None:
        return ["ativo inexistente"]
    with transaction(conn):
        if goal_id is None:
            cols = ", ".join(FIELDS)
            conn.execute(
                f"INSERT INTO goal ({cols}, created_at) VALUES ({', '.join('?' * len(FIELDS))}, ?)",
                (*(values[f] for f in FIELDS), now.isoformat(timespec="seconds")),
            )
        else:
            sets = ", ".join(f"{f} = ?" for f in FIELDS)
            conn.execute(
                f"UPDATE goal SET {sets} WHERE id = ?", (*(values[f] for f in FIELDS), goal_id)
            )
    return []


def set_done(conn: sqlite3.Connection, goal_id: int, done: bool, now: datetime) -> None:
    with transaction(conn):
        conn.execute(
            "UPDATE goal SET done_at = ? WHERE id = ?",
            (now.isoformat(timespec="seconds") if done else None, goal_id),
        )


def delete(conn: sqlite3.Connection, goal_id: int) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM goal WHERE id = ?", (goal_id,))


def get(conn: sqlite3.Connection, goal_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM goal WHERE id = ?", (goal_id,)).fetchone()
