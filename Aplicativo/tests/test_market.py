import json
from datetime import date
from decimal import Decimal
from urllib.error import URLError

import pytest

from financas.db import connect, migrate
from financas.services import market


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    return c


def payload(rows):
    return json.dumps([{"data": d, "valor": v} for d, v in rows]).encode()


class FakeSgs:
    """Serves synthetic data and records the URLs it was asked for."""

    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "sgs.433" in url:
            return payload([("01/01/2026", "0.50"), ("01/02/2026", "0.40")])
        if "sgs.12" in url:
            return payload([("02/01/2026", "0.05"), ("05/01/2026", "0.05"), ("30/01/2026", "0.05")])
        return None  # Selic: no data in range (SGS answers 404)


def test_windows_split_daily_series_under_ten_years():
    parts = market.windows(12, date(2010, 1, 1), date(2026, 1, 1))
    assert all((b - a).days < 3650 for a, b in parts) and parts[-1][1] == date(2026, 1, 1)
    assert market.windows(433, date(2010, 1, 1), date(2026, 1, 1)) == [
        (date(2010, 1, 1), date(2026, 1, 1))
    ]


def test_refresh_caches_with_date_filters_and_is_incremental(conn):
    fake = FakeSgs()
    results = market.refresh(conn, date(2026, 2, 1), fake)
    assert {r.name: r.added for r in results} == {"CDI": 3, "IPCA": 2, "Selic": 0}
    assert all("dataInicial=" in u and "dataFinal=01/02/2026" in u for u in fake.urls)
    fake.urls.clear()
    market.refresh(conn, date(2026, 2, 1), fake)
    assert any("dataInicial=31/01/2026" in u for u in fake.urls)  # only after the last cached day
    assert not market.needs_refresh(conn, date(2026, 2, 3))


def test_offline_refresh_records_error_and_keeps_cache(conn):
    market.refresh(conn, date(2026, 2, 1), FakeSgs())

    def offline(url):
        raise URLError("sem internet")

    results = market.refresh(conn, date(2026, 3, 1), offline)
    assert all(r.error for r in results)
    assert market.last_date(conn, 12) == date(2026, 1, 30)
    assert market.status(conn)["last_error"] is not None


def test_bad_payload_is_rejected(conn):
    results = market.refresh(conn, date(2026, 2, 1), lambda url: b'[{"data": "x", "valor": "1"}]')
    assert all(r.error and "inválida" in r.error for r in results if r.name != "Selic" or r.error)
    assert market.last_date(conn, 12) is None


def test_cdi_and_ipca_accumulation(conn):
    market.refresh(conn, date(2026, 2, 1), FakeSgs())
    cdi = market.cdi_return(conn, date(2026, 1, 1), date(2026, 1, 31))
    assert cdi == Decimal("1.0005") ** 3 - 1
    assert (
        market.cdi_return(conn, date(2026, 1, 2), date(2026, 1, 31)) == Decimal("1.0005") ** 2 - 1
    )
    assert market.cdi_return(conn, date(2026, 1, 1), date(2026, 3, 31)) is None  # not covered
    assert (
        market.ipca_return(conn, date(2025, 12, 31), date(2026, 2, 28))
        == Decimal("1.005") * Decimal("1.004") - 1
    )
    assert market.ipca_return(conn, date(2026, 1, 5), date(2026, 1, 25)) is None  # no whole month
