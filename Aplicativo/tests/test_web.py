from datetime import datetime

from financas.config import Paths
from financas.db import connect, migrate
from financas.services.migration import migrate_history
from financas.web import create_app
from tests.synthetic_workbook import build


def make_client(tmp_path, migrated: bool):
    paths = Paths(
        db=tmp_path / "financas.db",
        backups=tmp_path / "backups",
        master_sheet=build(tmp_path / "planilha.xlsx"),
        rules_csv=tmp_path / "regras.csv",
    )
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    if migrated:
        migrate_history(conn, paths.master_sheet, paths.backups, datetime(2026, 1, 1))
    conn.close()
    return create_app(paths).test_client()


def test_quality_page_shows_reconciliation_and_alerts(tmp_path):
    client = make_client(tmp_path, migrated=True)
    html = client.get("/qualidade").get_data(as_text=True)
    assert "Qualidade dos dados" in html
    assert "3/3" in html  # 2025-01, 2025-02 and 2099-01 match the sheet
    assert "Possíveis duplicatas" in html
    assert "-R$ 38,62" in html
    assert "Categoria &#39;Vestuario&#39; normalizado para &#39;Vestuário&#39;" in html


def test_quality_page_empty_state(tmp_path):
    client = make_client(tmp_path, migrated=False)
    assert "Nenhum histórico migrado" in client.get("/qualidade").get_data(as_text=True)


def test_root_redirects_to_dashboard(tmp_path):
    response = make_client(tmp_path, migrated=False).get("/")
    assert response.status_code == 302 and response.location.endswith("/painel")


def test_quality_page_resolves_alerts(tmp_path):
    import re

    client = make_client(tmp_path, migrated=True)
    html = client.get("/qualidade").get_data(as_text=True)
    assert "Desconsiderar 1" in html and "Marcar todas como verificadas" in html
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', html)[1]
    alert_id = re.search(
        r'/qualidade/(\d+)"[^>]*>\s*<input[^>]*>\s*<input[^>]*value="exclude_duplicates"', html
    )
    response = client.post(
        f"/qualidade/{alert_id[1]}", data={"csrf": token, "acao": "exclude_duplicates"}
    )
    assert response.status_code == 302
    page = client.get("/qualidade").get_data(as_text=True)
    assert "desconsiderado" in page and "Possíveis duplicatas" not in page
