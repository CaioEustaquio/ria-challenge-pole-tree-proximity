"""Testes da interface web servida pela própria API."""

from __future__ import annotations

import re

from app.fabrica import DIR_FRONTEND


def test_interface_web_disponivel(client):
    resposta = client.get("/ui/")

    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]
    assert "TREE2WIRE" in resposta.text
    assert resposta.headers["cache-control"] == "no-cache"


def test_raiz_redireciona_para_interface(client):
    resposta = client.get("/", follow_redirects=False)

    assert resposta.status_code in (302, 303, 307)
    assert resposta.headers["location"] == "/ui/"


def test_arquivos_referenciados_pela_interface_existem(client):
    html = client.get("/ui/").text
    for caminho in re.findall(r'(?:href|src)="\./([^"]+)"', html):
        assert client.get(f"/ui/{caminho}").status_code == 200, caminho

    for modulo in [DIR_FRONTEND / "app.js", *DIR_FRONTEND.glob("telas/*.js")]:
        for importado in re.findall(r'from "([^"]+)"', modulo.read_text("utf-8")):
            assert (modulo.parent / importado).is_file(), f"{modulo.name}: {importado}"


def test_interface_nao_expoe_api_key(client):
    for arquivo in [*DIR_FRONTEND.rglob("*.js"), DIR_FRONTEND / "index.html"]:
        caminho = arquivo.relative_to(DIR_FRONTEND).as_posix()
        assert "chave-de-teste-123" not in client.get(f"/ui/{caminho}").text
