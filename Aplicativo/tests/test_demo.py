from datetime import date

from financas import demo
from financas.web import create_app


def test_demo_database_builds_and_all_pages_render(tmp_path):
    paths = demo.build(tmp_path / "demo.db", date(2026, 11, 25))
    client = create_app(paths).test_client()
    for url in ("/painel", "/lancamentos", "/orcamento", "/metas", "/patrimonio", "/qualidade"):
        assert client.get(url).status_code == 200, url
    assert "Olá, Ana" in client.get("/painel").get_data(as_text=True)
