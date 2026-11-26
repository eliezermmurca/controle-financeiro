import io
import re
from datetime import datetime
from decimal import Decimal

import openpyxl
import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.services.migration import migrate_history
from financas.web import create_app
from tests.synthetic_workbook import build

ALL = "inicio=2000-01-01&fim=2100-12-31"


@pytest.fixture
def client(tmp_path):
    paths = Paths(tmp_path / "f.db", tmp_path / "bk", build(tmp_path / "p.xlsx"), tmp_path / "r")
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    migrate_history(conn, paths.master_sheet, paths.backups, datetime(2026, 1, 1))
    conn.close()
    c = create_app(paths).test_client()
    c.db_path = paths.db
    return c


def csrf(client, url):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', client.get(url).get_data(as_text=True))[1]


def first_entry_id(client):
    html = client.get(f"/lancamentos?{ALL}&q=Loja").get_data(as_text=True)
    return int(re.search(r"/lancamentos/(\d+)\?", html)[1])


def test_list_shows_filtered_totals(client):
    html = client.get("/lancamentos?inicio=2025-01-01&fim=2025-01-31").get_data(as_text=True)
    assert "R$ 2.000,00" in html and "-R$ 49,12" in html and "Loja B" in html
    assert "<td>Mercado A</td>" in html and "<td>Assinatura C</td>" not in html


def test_export_xlsx_matches_screen_totals(client):
    response = client.get(f"/lancamentos/exportar.xlsx?{ALL}&tipo=expense")
    assert response.status_code == 200
    assert "attachment" in response.headers["Content-Disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(response.data))
    total = sum(
        Decimal(str(r[9])) for r in wb["Lançamentos"].iter_rows(min_row=2, values_only=True)
    )
    html = client.get(f"/lancamentos?{ALL}&tipo=expense").get_data(as_text=True)
    assert f"-R$ {abs(total):.2f}".replace(".", ",") in html


def test_edit_entry_updates_treated_layer_only(client):
    entry_id = first_entry_id(client)
    url = f"/lancamentos/{entry_id}"
    html = client.get(url).get_data(as_text=True)
    assert "planilha, linha" in html
    form = dict(re.findall(r'name="(\w+)" value="([^"]*)"', html))
    form.update(item="Loja Renomeada", csrf=csrf(client, url), voltar="/lancamentos?" + ALL)
    form.setdefault("kind", "expense")
    form.setdefault("status", "confirmed")
    response = client.post(url, data=form)
    assert response.status_code == 302 and response.location.startswith("/lancamentos?")
    conn = connect(client.db_path)
    item, updated = conn.execute(
        "SELECT item, updated_at FROM entry WHERE id = ?", (entry_id,)
    ).fetchone()
    raw = conn.execute("SELECT count(*) FROM raw_sheet_row WHERE cells_json LIKE '%Renomeada%'")
    assert item == "Loja Renomeada" and updated and raw.fetchone()[0] == 0


def test_edit_rejects_invalid_and_external_redirect(client):
    entry_id = first_entry_id(client)
    url = f"/lancamentos/{entry_id}"
    data = {
        "csrf": csrf(client, url), "date": "2025-01-11", "amount_milli": "abc",
        "kind": "expense", "item": "x", "status": "confirmed", "voltar": "https://example.com",
    }  # fmt: skip
    html = client.post(url, data=data).get_data(as_text=True)
    assert "valor em formato inválido" in html
    data["amount_milli"] = "-1,00"
    response = client.post(url, data=data)
    assert response.location == "/lancamentos"


def test_soft_delete_removes_from_totals(client):
    entry_id = first_entry_id(client)
    url = f"/lancamentos/{entry_id}"
    client.post(f"{url}/excluir", data={"csrf": csrf(client, url)})
    assert client.get(url).status_code == 404
    conn = connect(client.db_path)
    assert conn.execute("SELECT deleted_at FROM entry WHERE id = ?", (entry_id,)).fetchone()[0]


def test_empty_filters_are_not_preselected(client):
    html = client.get("/lancamentos").get_data(as_text=True)
    assert "selected>(vazio)" not in html
    html = client.get(f"/lancamentos?{ALL}&categoria=__none__").get_data(as_text=True)
    assert html.count("selected>(vazio)") == 1 and "Mercado A" in html


def test_new_entry_page_adds_expense_with_positive_value(client):
    token = csrf(client, "/lancamentos/novo")
    data = {"csrf": token, "date": "2025-01-25", "amount_milli": "12,00", "kind": "expense",
            "status": "confirmed", "item": "Pastel", "category": "Alimentação"}  # fmt: skip
    response = client.post("/lancamentos/novo", data=data)
    assert response.status_code == 302
    html = client.get(f"/lancamentos?{ALL}&q=Pastel").get_data(as_text=True)
    assert "-R$ 12,00" in html and "digitado" in html


def test_bulk_change_selected_and_whole_filter(client):
    url = f"/lancamentos?{ALL}"
    html = client.get(url).get_data(as_text=True)
    ids = re.findall(r'name="ids" value="(\d+)"', html)
    token = csrf(client, url)
    data = {
        "csrf": token,
        "escopo": "selecionados",
        "campo": "category",
        "valor": "Nova Cat",
        "ids": ids[:2],
        "voltar": url,
    }
    assert client.post("/lancamentos/massa", data=data).status_code == 302
    assert (
        client.get(f"/lancamentos?{ALL}&categoria=Nova Cat")
        .get_data(as_text=True)
        .count('name="ids"')
        == 2
    )
    data = {"csrf": token, "escopo": "filtro", "f_inicio": "2000-01-01", "f_fim": "2100-12-31",
            "f_q": "Mercado", "campo": "motive", "valor": "Mercado", "voltar": url}  # fmt: skip
    client.post("/lancamentos/massa", data=data)
    html = client.get(f"/lancamentos?{ALL}&motivo=Mercado").get_data(as_text=True)
    assert html.count('name="ids"') == 3


def test_lists_page_create_rename_merge(client):
    token = csrf(client, "/listas")
    client.post("/listas/category", data={"csrf": token, "acao": "criar", "nome": "Pets"})
    assert "Pets" in client.get("/listas").get_data(as_text=True)
    client.post(
        "/listas/category",
        data={"csrf": token, "acao": "renomear", "atual": "Lazer", "nome": "Pets"},
    )
    html = client.get("/listas").get_data(as_text=True)
    assert "juntado" in html or ">Lazer<" not in html
    assert client.get("/listas?tipo=motive").status_code == 200
    assert client.get("/listas?tipo=x").status_code == 404
