from datetime import date, datetime
from pathlib import Path

import pytest

from financas.db import connect, migrate
from financas.money import format_input
from financas.parsers.assets_seed import HEADER
from financas.repositories import assets as repo
from financas.repositories import statements as stmt_repo
from financas.services import importer, patrimony

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 1, 10)
SEED_ROWS = [
    "Conta;Banco Exemplo;cash;Conta;não;sim;;;;;1.000,00;04/01/2026;",
    "Caixinha A;Banco Exemplo;rdb;Reserva;sim;sim;;100% CDI;;;2.000,00;04/01/2026;",
    "Caixinha B;Banco Exemplo;rdb;Reserva;sim;sim;;110% CDI;;;500,00;04/01/2026;",
    "LCA X;Banco Exemplo;lca;Renda fixa com prazo;não;não;28/04/2028;90% CDI;;"
    "4.300,00;4.300,00;05/01/2026;LCA - Banco Exemplo",
    "Ação Y;Corretora;stock;Renda variável;não;não;;;100;1.000,00;800,00;04/01/2026;",
]
SEED = "\n".join([";".join(HEADER), *SEED_ROWS]) + "\n"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    seed = tmp_path / "seed.csv"
    seed.write_text(SEED, encoding="utf-8")
    assert patrimony.seed_assets(c, seed, tmp_path / "bk", NOW) == 5
    assert patrimony.seed_assets(c, seed, tmp_path / "bk", NOW) == 0  # only into empty table
    return c


def asset_id(conn, name):
    return next(a["id"] for a in repo.list_assets(conn) if a["name"] == name)


def import_fixture(conn, tmp_path, name):
    stmt_repo.add_self_alias(conn, "Fulano de Tal Teste")
    staged = importer.stage_upload(conn, [(name, (FIXTURES / name).read_bytes())], NOW)
    forms = {}
    for st in stmt_repo.staged_rows(conn, staged.batch_id):
        forms[st["id"]] = {
            "action": st["action"], "date": st["date"], "kind": st["kind"],
            "amount_milli": format_input(st["amount_milli"]),
            "item": st["item"] or "Caixinha B", "category": st["category"] or "",
            "description": "", "motive": st["motive"] or "",
            "payment_method": st["payment_method"] or "",
            "installment_number": "", "installment_total": "",
        }  # fmt: skip
    assert importer.confirm(conn, staged.batch_id, forms, tmp_path / "bk", NOW) == {}


def test_overview_totals_allocation_and_profit(conn):
    o = patrimony.build_overview(conn, date(2026, 1, 10))
    assert o.total_milli == 8_600_000 and o.reserve_milli == 2_500_000
    stock = next(v for v in o.assets if v.row["name"] == "Ação Y")
    assert stock.profit_milli == -200_000
    assert [v.row["name"] for v in o.maturities] == ["LCA X"]
    assert o.by_class["Renda variável"] == 800_000


def test_imported_transfers_link_by_alias_and_feed_yield(conn, tmp_path):
    import_fixture(conn, tmp_path, "account_jan_a.csv")
    lca = asset_id(conn, "LCA X")
    linked = repo.linked_transfers(conn, lca)
    assert [r["amount_milli"] for r in linked] == [-4_300_000]
    # self transfer whose item names an asset is linked too
    assert [r["item"] for r in repo.linked_transfers(conn, asset_id(conn, "Caixinha B"))]
    unlinked = {r["item"] for r in repo.unlinked_transfers(conn)}
    assert unlinked == {"RDB"}  # ambiguous: which Caixinha?
    rdb = next(r for r in repo.unlinked_transfers(conn) if r["amount_milli"] == -900_000)
    patrimony.link(conn, rdb["id"], asset_id(conn, "Caixinha A"), remember=False)
    assert (
        patrimony.save_snapshots(
            conn, "31/01/2026", {asset_id(conn, "Caixinha A"): "2.910,00"}, NOW
        )
        == []
    )
    o = patrimony.build_overview(conn, date(2026, 2, 1))
    caixinha = next(v for v in o.assets if v.row["name"] == "Caixinha A")
    (period,) = caixinha.periods
    assert (period.deposits_milli, period.gain_milli) == (900_000, 10_000)
    assert o.passive_income == {"2026-01": 10_000}


def test_remembered_link_creates_alias_and_links_similar(conn, tmp_path):
    import_fixture(conn, tmp_path, "account_jan_a.csv")
    rdb = repo.unlinked_transfers(conn)[0]
    patrimony.link(conn, rdb["id"], asset_id(conn, "Caixinha A"), remember=True)
    assert repo.unlinked_transfers(conn) == []


def test_only_transfers_can_be_linked(conn, tmp_path):
    import_fixture(conn, tmp_path, "account_jan_a.csv")
    expense = conn.execute("SELECT id FROM entry WHERE kind = 'expense'").fetchone()[0]
    with pytest.raises(ValueError):
        patrimony.link(conn, expense, asset_id(conn, "Caixinha A"), remember=False)


def test_snapshot_validation_is_all_or_nothing(conn):
    a, b = asset_id(conn, "Caixinha A"), asset_id(conn, "Caixinha B")
    errors = patrimony.save_snapshots(conn, "31/01/2026", {a: "10,00", b: "-1,00"}, NOW)
    assert errors and "Caixinha B" in errors[0]
    assert len(repo.snapshots(conn)[a]) == 1
    assert patrimony.save_snapshots(conn, "31/01/2026", {a: "10,00", b: ""}, NOW) == []
    assert len(repo.snapshots(conn)[a]) == 2 and len(repo.snapshots(conn)[b]) == 1


def test_asset_form_validation(conn):
    errors = patrimony.save_asset(conn, None, {"name": "", "kind": "x", "asset_class": "y"})
    assert "Nome é obrigatório" in errors and len(errors) >= 2
    ok = {"name": "Tesouro Z", "kind": "treasury", "asset_class": "Renda fixa com prazo",
          "maturity_date": "2032-08-15", "cost_basis_milli": "1.000,00"}  # fmt: skip
    assert patrimony.save_asset(conn, None, ok) == []
    assert patrimony.save_asset(conn, None, ok) == ["já existe um ativo com esse nome"]
