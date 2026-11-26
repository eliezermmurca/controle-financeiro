from datetime import datetime

import pytest

from financas.db import connect, migrate
from financas.services import quality_actions as qa
from financas.services.migration import migrate_history
from tests.synthetic_workbook import build, history_row

NOW = datetime(2026, 1, 1)


@pytest.fixture
def conn(tmp_path):
    rows = [
        history_row(datetime(2025, 1, 6), "Loja", "Lazer", -10),
        history_row(datetime(2025, 1, 6), "Loja", "Lazer", -10),
        history_row(datetime(2025, 1, 7), "Mercado", None, -20, "Pix"),
        history_row(datetime(2025, 1, 8), "Parcelado", "Casa", -30),
    ]
    rows[3][7], rows[3][8] = 1, 4  # Parcela=1, Parcela paga=4 → swapped
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    migrate_history(c, build(tmp_path / "p.xlsx", rows), tmp_path / "bk", NOW)
    return c


def alert(conn, kind):
    return conn.execute(
        "SELECT * FROM review_alert WHERE kind = ? AND status = 'open' ORDER BY id", (kind,)
    ).fetchone()


def test_exclude_duplicates_keeps_the_first(conn):
    raw = conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0]
    qa.resolve(conn, alert(conn, "exact_duplicate")["id"], "exclude_duplicates", None, NOW)
    statuses = [
        r[0] for r in conn.execute("SELECT status FROM entry WHERE item = 'Loja' ORDER BY id")
    ]
    assert statuses == ["confirmed", "excluded"]
    assert alert(conn, "exact_duplicate") is None
    assert conn.execute("SELECT group_concat(cells_json) FROM raw_sheet_row").fetchone()[0] == raw


def test_fill_missing_category_creates_lookup(conn):
    a = alert(conn, "missing_category")
    qa.resolve(conn, a["id"], "set_field", "Alimentação Nova", NOW)
    assert (
        conn.execute("SELECT category FROM entry WHERE id = ?", (a["entry_id"],)).fetchone()[0]
        == "Alimentação Nova"
    )
    with pytest.raises(ValueError):
        qa.resolve(conn, a["id"], "set_field", "x", NOW)  # already resolved


def test_swap_installment_and_dismiss_group(conn):
    a = alert(conn, "invalid_installment")
    qa.resolve(conn, a["id"], "swap_installment", None, NOW)
    row = conn.execute(
        "SELECT installment_number, installment_total FROM entry WHERE id = ?", (a["entry_id"],)
    )
    assert tuple(row.fetchone()) == (1, 4)
    variant = alert(conn, "name_variant")
    assert "1 pendência" in qa.resolve(conn, variant["id"], "dismiss_group", None, NOW)


def test_invalid_actions_are_refused(conn):
    a = alert(conn, "missing_category")
    with pytest.raises(ValueError):
        qa.resolve(conn, a["id"], "set_field", "  ", NOW)
    with pytest.raises(ValueError):
        qa.resolve(conn, a["id"], "swap_installment", None, NOW)
    with pytest.raises(ValueError):
        qa.resolve(conn, a["id"], "explode", None, NOW)


def test_recheck_dismisses_duplicates_with_different_descriptions(conn):
    ids = [
        r[0]
        for r in conn.execute("SELECT entry_id FROM review_alert WHERE kind = 'exact_duplicate'")
    ]
    conn.execute("UPDATE entry SET description = 'Outra coisa' WHERE id = ?", (ids[1],))
    assert qa.recheck_duplicates(conn, NOW) == 2  # both rows now stand alone
    assert alert(conn, "exact_duplicate") is None
