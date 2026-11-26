"""Vehicle market values from the public FIPE table (parallelum.com.br mirror, no key).

Only vehicle codes are sent; lists are cached locally for 30 days and the app keeps working
offline with the last stored value. A vehicle's FIPE value becomes a balance snapshot.
"""

import json
import sqlite3
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from financas.db import transaction
from financas.money import parse_brl
from financas.repositories import assets as asset_repo

BASE_URL = "https://parallelum.com.br/fipe/api/v1"
TIMEOUT_SECONDS = 10
CACHE_DAYS = 30
VEHICLE_TYPES = {"carros": "🚗 Carro", "motos": "🏍️ Moto", "caminhoes": "🚚 Caminhão"}

Fetcher = Callable[[str], bytes]


def http_fetch(path: str) -> bytes:
    request = urllib.request.Request(BASE_URL + path, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


class FipeError(Exception):
    """FIPE could not be reached or answered something unexpected."""


def _get(conn: sqlite3.Connection, path: str, fetch: Fetcher | None, max_age_days: int | None):
    row = conn.execute("SELECT body, fetched_at FROM fipe_cache WHERE path = ?", (path,)).fetchone()
    fresh = (
        row
        and max_age_days is not None
        and (datetime.now() - datetime.fromisoformat(row["fetched_at"]))
        < timedelta(days=max_age_days)
    )
    if fresh:
        return json.loads(row["body"])
    try:
        body = json.loads((fetch or http_fetch)(path))
    except (OSError, ValueError) as exc:  # offline, timeout, HTTP error, bad JSON
        if row:
            return json.loads(row["body"])
        raise FipeError(f"não foi possível consultar a FIPE: {exc}") from exc
    with transaction(conn):
        conn.execute(
            "INSERT INTO fipe_cache (path, body, fetched_at) VALUES (?, ?, ?) "
            "ON CONFLICT (path) DO UPDATE SET body = excluded.body, "
            "fetched_at = excluded.fetched_at",
            (
                path,
                json.dumps(body, ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
    return body


def _check_type(vehicle_type: str) -> None:
    if vehicle_type not in VEHICLE_TYPES:
        raise FipeError("tipo de veículo inválido")


def _code(value: str) -> str:
    if not value or not all(c.isalnum() or c == "-" for c in value):
        raise FipeError("código FIPE inválido")
    return value


def brands(conn, vehicle_type: str, fetch: Fetcher | None = None) -> list[dict]:
    _check_type(vehicle_type)
    return _get(conn, f"/{vehicle_type}/marcas", fetch, CACHE_DAYS)


def models(conn, vehicle_type: str, brand: str, fetch: Fetcher | None = None) -> list[dict]:
    _check_type(vehicle_type)
    return _get(conn, f"/{vehicle_type}/marcas/{_code(brand)}/modelos", fetch, CACHE_DAYS)[
        "modelos"
    ]


def years(
    conn, vehicle_type: str, brand: str, model: str, fetch: Fetcher | None = None
) -> list[dict]:
    _check_type(vehicle_type)
    path = f"/{vehicle_type}/marcas/{_code(brand)}/modelos/{_code(model)}/anos"
    return _get(conn, path, fetch, CACHE_DAYS)


@dataclass(frozen=True)
class FipeValue:
    value_milli: int
    label: str
    fipe_code: str
    reference: str


def value(conn, vehicle_type, brand, model, year, fetch: Fetcher | None = None) -> FipeValue:
    _check_type(vehicle_type)
    path = f"/{vehicle_type}/marcas/{_code(brand)}/modelos/{_code(model)}/anos/{_code(year)}"
    body = _get(conn, path, fetch, 1)  # values change monthly; refresh at most daily
    try:
        return FipeValue(
            parse_brl(body["Valor"]),
            f"{body['Marca']} {body['Modelo']} {body['AnoModelo']} {body['Combustivel']}",
            body["CodigoFipe"],
            body["MesReferencia"],
        )
    except (KeyError, ValueError) as exc:
        raise FipeError("resposta da FIPE inesperada") from exc


def link_and_update(
    conn,
    asset_id: int,
    vehicle_type: str,
    brand: str,
    model: str,
    year: str,
    today: date,
    fetch: Fetcher | None = None,
) -> FipeValue:
    """Store which FIPE entry values the asset and record today's value as its balance."""
    if asset_repo.get_asset(conn, asset_id) is None:
        raise FipeError("bem não encontrado")
    found = value(conn, vehicle_type, brand, model, year, fetch)
    stamp = datetime.now().isoformat(timespec="seconds")
    with transaction(conn):
        conn.execute(
            """INSERT INTO asset_fipe (asset_id, vehicle_type, brand_code, model_code, year_code,
                   label, fipe_code, reference, last_value_milli, fetched_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (asset_id) DO UPDATE SET vehicle_type = excluded.vehicle_type,
                   brand_code = excluded.brand_code, model_code = excluded.model_code,
                   year_code = excluded.year_code, label = excluded.label,
                   fipe_code = excluded.fipe_code, reference = excluded.reference,
                   last_value_milli = excluded.last_value_milli,
                   fetched_at = excluded.fetched_at""",
            (asset_id, vehicle_type, brand, model, year, found.label, found.fipe_code,
             found.reference, found.value_milli, stamp),
        )  # fmt: skip
        asset_repo.upsert_snapshot(conn, asset_id, today.isoformat(), found.value_milli, stamp)
    return found


def refresh_all(
    conn, today: date, fetch: Fetcher | None = None, max_age_days: int = 30
) -> list[str]:
    """Update every linked vehicle whose value is older than `max_age_days`. Returns errors."""
    errors = []
    for link in conn.execute("SELECT * FROM asset_fipe").fetchall():
        fetched = link["fetched_at"]
        if fetched and (today - date.fromisoformat(fetched[:10])).days < max_age_days:
            continue
        try:
            link_and_update(conn, link["asset_id"], link["vehicle_type"], link["brand_code"],
                            link["model_code"], link["year_code"], today, fetch)  # fmt: skip
        except FipeError as exc:
            errors.append(f"{link['label']}: {exc}")
    return errors


def links(conn) -> dict[int, sqlite3.Row]:
    return {r["asset_id"]: r for r in conn.execute("SELECT * FROM asset_fipe")}
