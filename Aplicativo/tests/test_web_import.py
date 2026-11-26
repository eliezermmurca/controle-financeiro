import io
import re
from pathlib import Path

import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.web import create_app

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def client(tmp_path):
    paths = Paths(tmp_path / "f.db", tmp_path / "bk", tmp_path / "p.xlsx", tmp_path / "r.csv")
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    conn.close()
    app = create_app(paths)
    c = app.test_client()
    c.db_path = paths.db
    return c


def csrf(client, url="/importar"):
    html = client.get(url).get_data(as_text=True)
    return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)


def upload(client, *names):
    data = {
        "csrf": csrf(client),
        "files": [(io.BytesIO((FIXTURES / n).read_bytes()), n) for n in names],
    }
    return client.post("/importar", data=data, content_type="multipart/form-data")


def form_fields(html):
    fields = dict(re.findall(r'name="(r-\d+-\w+)" value="([^"]*)"', html))
    for name, value in re.findall(
        r'<select name="(r-\d+-\w+)"[^>]*>.*?value="(\w+)" selected', html, re.S
    ):
        fields[name] = value
    return fields


def entries(client):
    conn = connect(client.db_path)
    try:
        return conn.execute("SELECT count(*) FROM entry").fetchone()[0]
    finally:
        conn.close()


def test_post_without_csrf_is_rejected(client):
    assert client.post("/importar", data={}).status_code == 400


def test_upload_review_and_confirm_flow(client):
    response = upload(client, "card_2026-02.csv")
    assert response.status_code == 302
    review_url = response.location
    html = client.get(review_url).get_data(as_text=True)
    assert "Novos" in html and "Ignorados" in html and "Pagamento recebido" in html
    assert entries(client) == 0
    data = {"csrf": csrf(client, review_url), "op": "confirm", **form_fields(html)}
    done = client.post(review_url, data=data)
    assert done.status_code == 302 and done.location.endswith("/importacoes")
    assert entries(client) == 7
    history = client.get("/importacoes").get_data(as_text=True)
    assert "Confirmado" in history and "Desfazer" in history


def test_invalid_edit_rerenders_with_errors(client):
    review_url = upload(client, "card_2026-02.csv").location
    html = client.get(review_url).get_data(as_text=True)
    fields = form_fields(html)
    first_item = next(k for k in fields if k.endswith("-item"))
    fields[first_item] = ""
    data = {"csrf": csrf(client, review_url), "op": "confirm", **fields}
    page = client.post(review_url, data=data).get_data(as_text=True)
    assert "Item é obrigatório" in page and entries(client) == 0


def test_bad_file_reported(client):
    response = client.post(
        "/importar",
        data={"csrf": csrf(client), "files": [(io.BytesIO(b"print(1)"), "x.py")]},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "só arquivos .csv" in response.get_data(as_text=True)


def test_self_alias_add_and_remove(client):
    token = csrf(client)
    client.post("/importar/meus-nomes", data={"csrf": token, "name": "Fulano Teste"})
    assert "Fulano Teste" in client.get("/importar").get_data(as_text=True)
    client.post("/importar/meus-nomes", data={"csrf": token, "remove": "Fulano Teste"})
    assert "Nenhum nome cadastrado" in client.get("/importar").get_data(as_text=True)


def test_template_download_parses_back(client):
    response = client.get("/importar/modelo.csv")
    assert response.status_code == 200 and "attachment" in response.headers["Content-Disposition"]
    from financas.parsers.detect import parse_statement

    assert parse_statement("modelo.csv", response.data).format == "generic_csv"


def test_health_and_shutdown(client, monkeypatch):
    import threading

    started = []
    monkeypatch.setattr(
        threading, "Timer", lambda *a, **k: type("T", (), {"start": lambda s: started.append(a)})()
    )
    assert client.get("/saude").data == b"financas"
    html = client.get("/importar").get_data(as_text=True)
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', html)[1]
    response = client.post("/encerrar", data={"csrf": token})
    assert "Finanças encerrado" in response.get_data(as_text=True) and len(started) == 1
