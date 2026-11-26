from datetime import datetime

import pytest

from financas.db import connect, migrate
from financas.services import bulk
from financas.services.migration import migrate_history
from tests.synthetic_workbook import build

NOW = datetime(2026, 1, 1)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    migrate_history(c, build(tmp_path / "p.xlsx"), tmp_path / "bk", NOW)
    return c


def ids(conn, item):
    return [r[0] for r in conn.execute("SELECT id FROM entry WHERE item = ?", (item,))]


def test_bulk_category_creates_new_category_and_keeps_raw(conn):
    raw = conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0]
    n = bulk.bulk_update(conn, ids(conn, "Mercado A"), "category", "Supermercado", NOW)
    assert n == 3
    assert {r[0] for r in conn.execute("SELECT category FROM entry WHERE item = 'Mercado A'")} == {
        "Supermercado"
    }
    assert conn.execute("SELECT 1 FROM category WHERE name = 'Supermercado'").fetchone()
    assert conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0] == raw


def test_bulk_validation_and_delete(conn):
    with pytest.raises(ValueError):
        bulk.bulk_update(conn, ids(conn, "Loja B"), "item", " ", NOW)
    with pytest.raises(ValueError):
        bulk.bulk_update(conn, ids(conn, "Loja B"), "amount_milli", "1", NOW)
    with pytest.raises(ValueError):
        bulk.bulk_update(conn, [], "category", "X", NOW)
    assert bulk.bulk_update(conn, ids(conn, "Loja B"), "status", "excluded", NOW) == 1
    assert bulk.bulk_delete(conn, ids(conn, "Loja B"), NOW) == 1


def test_rename_and_merge_categories(conn):
    assert "renomeado" in bulk.rename_or_merge(conn, "category", "Lazer", "Diversão", NOW)
    assert conn.execute("SELECT count(*) FROM entry WHERE category = 'Diversão'").fetchone()[0] == 1
    # merge Higiene (budget only) into Alimentação, which also has a budget: target budget wins
    assert "juntado" in bulk.rename_or_merge(conn, "category", "Higiene", "Alimentação", NOW)
    assert conn.execute("SELECT count(*) FROM category WHERE name = 'Higiene'").fetchone()[0] == 0
    assert (
        conn.execute("SELECT limit_milli FROM budget WHERE category = 'Alimentação'").fetchone()[0]
        == -700_000
    )
    mapping = conn.execute("SELECT target_value FROM value_mapping WHERE source_value = 'Higiênie'")
    assert mapping.fetchone()[0] == "Alimentação"


def test_remove_only_unused(conn):
    bulk.create(conn, "motive", "Novo motivo")
    bulk.remove(conn, "motive", "Novo motivo")
    with pytest.raises(ValueError, match="em uso"):
        bulk.remove(conn, "category", "Alimentação")
    usage = {u["name"]: u for u in bulk.list_usage(conn, "category")}
    assert usage["Alimentação"]["entry"] == 2 and usage["Alimentação"]["budget"] == 1
