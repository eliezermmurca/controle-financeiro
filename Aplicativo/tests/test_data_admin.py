import re
from datetime import date, datetime
from pathlib import Path

import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.services import data_admin, example_data, importer
from financas.web import create_app

TODAY = date(2026, 11, 25)
EXAMPLES = Path(__file__).resolve().parents[2] / "exemplos"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    yield c
    c.close()


def test_example_loads_only_into_an_empty_database(conn, tmp_path):
    assert data_admin.is_empty(conn) and not example_data.is_loaded(conn)
    data_admin.load_example(conn, tmp_path / "bk", TODAY)
    counts = data_admin.counts(conn)
    assert counts["entries"] > 100 and counts["assets"] == 6 and counts["goals"] == 2
    assert example_data.is_loaded(conn)
    with pytest.raises(ValueError):
        data_admin.load_example(conn, tmp_path / "bk", TODAY)


def test_erase_requires_the_confirmation_word(conn, tmp_path):
    data_admin.load_example(conn, tmp_path / "bk", TODAY)
    with pytest.raises(ValueError):
        data_admin.erase_all(conn, tmp_path / "bk", "apagar sim")
    assert data_admin.counts(conn)["entries"] > 0


def test_erase_backs_up_then_leaves_a_fresh_empty_schema(conn, tmp_path):
    data_admin.load_example(conn, tmp_path / "bk", TODAY)
    entries = data_admin.counts(conn)["entries"]
    saved = data_admin.erase_all(conn, tmp_path / "bk", " APAGAR ")
    assert data_admin.is_empty(conn) and not example_data.is_loaded(conn)
    assert set(data_admin.counts(conn).values()) == {0}
    assert conn.execute("SELECT count(*) FROM account").fetchone()[0] == 2  # seeded by migration
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    old = connect(saved)
    assert old.execute("SELECT count(*) FROM entry").fetchone()[0] == entries
    old.close()
    # raw layers are immutable again after the rebuild
    data_admin.load_example(conn, tmp_path / "bk", TODAY)
    with pytest.raises(Exception, match="immutable"):
        conn.execute("DELETE FROM raw_sheet_row")


def test_example_statements_stage_for_review(conn, tmp_path):
    data_admin.load_example(conn, tmp_path / "bk", TODAY)
    names = ["Nubank_2026-12-05.csv", "NU_conta_2026-11.csv", "extrato_exemplo.ofx",
             "extrato_outro_banco.csv", "modelo_importacao.csv"]  # fmt: skip
    files = [(n, (EXAMPLES / n).read_bytes()) for n in names]
    staged = importer.stage_upload(conn, files, datetime(2026, 11, 26))
    assert staged.batch_id is not None
    assert all("deixada de fora" in e for e in staged.errors)  # only balance-row warnings
    kinds = dict(conn.execute(
        "SELECT kind, count(*) FROM staged_row WHERE batch_id = ? GROUP BY kind",
        (staged.batch_id,),
    ).fetchall())  # fmt: skip
    assert kinds.get("transfer", 0) >= 3 and kinds.get("expense", 0) >= 5


def _csrf(client, url):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', client.get(url).get_data(as_text=True))[1]


def test_data_page_loads_example_shows_banner_and_erases(tmp_path):
    paths = Paths(tmp_path / "f.db", tmp_path / "bk", tmp_path / "none.xlsx", tmp_path / "r")
    c = connect(paths.db)
    migrate(c, paths.backups)
    c.close()
    client = create_app(paths).test_client()
    assert "Carregar dados de exemplo" in client.get("/dados").get_data(as_text=True)
    client.post("/dados/exemplo", data={"csrf": _csrf(client, "/dados")})
    assert "dados fictícios de exemplo" in client.get("/painel").get_data(as_text=True)
    page = client.post(
        "/dados/apagar", data={"csrf": _csrf(client, "/dados"), "confirmar": "não"},
        follow_redirects=True,
    ).get_data(as_text=True)  # fmt: skip
    assert "Digite APAGAR" in page
    page = client.post(
        "/dados/apagar", data={"csrf": _csrf(client, "/dados"), "confirmar": "APAGAR"},
        follow_redirects=True,
    ).get_data(as_text=True)  # fmt: skip
    assert "Tudo apagado" in page
    assert "dados fictícios de exemplo" not in client.get("/painel").get_data(as_text=True)
    assert list(paths.backups.glob("*antes_de_apagar_tudo.db"))
