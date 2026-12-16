"""Testes da interface web servida pela própria API."""

from __future__ import annotations


def test_interface_web_disponivel(client):
    resposta = client.get("/ui/")

    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]
    assert 'id="form-analise"' in resposta.text
    assert "X-API-Key" in resposta.text
    # A chave configurada no servidor nunca pode aparecer no HTML.
    assert "chave-de-teste-123" not in resposta.text


def test_assets_da_interface_disponiveis(client):
    javascript = client.get("/ui/app.js")
    estilos = client.get("/ui/styles.css")

    assert javascript.status_code == 200
    assert "javascript" in javascript.headers["content-type"]
    assert "/v1/analisar" in javascript.text
    assert estilos.status_code == 200
    assert "text/css" in estilos.headers["content-type"]


def test_raiz_redireciona_para_interface(client):
    resposta = client.get("/", follow_redirects=False)

    assert resposta.status_code in (302, 303, 307)
    assert resposta.headers["location"] == "/ui/"


def test_interface_nao_expoe_api_key_no_javascript(client):
    resposta = client.get("/ui/app.js")

    assert "chave-de-teste-123" not in resposta.text


def test_interface_possui_bloco_depth_pro_para_adm(client):
    html = client.get("/ui/")
    js = client.get("/ui/app.js")

    assert html.status_code == 200
    assert 'id="bloco-depth"' in html.text
    assert 'id="depth-img"' in html.text
    assert "/v1/perfil" in js.text
    assert "imagem_profundidade" in js.text


def test_pasta_frontend_possui_yolo_overlay_e_depth_pro_para_adm():
    from pathlib import Path

    raiz_frontend = Path(__file__).resolve().parent.parent / "frontend"
    html = (raiz_frontend / "index.html").read_text(encoding="utf-8")
    js = (raiz_frontend / "app.js").read_text(encoding="utf-8")

    assert 'id="yolo-overlay"' in html
    assert 'id="depth-card"' in html
    assert 'id="depth-img"' in html
    assert "/v1/perfil" in js
    assert "imagem_profundidade" in js
