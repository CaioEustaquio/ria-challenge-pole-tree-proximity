"""Login, permissões e ciclo de vida das ocorrências pela API."""

from __future__ import annotations

import io
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.banco import Banco
from app.fabrica import criar_app
from app.services.armazenamento import ArmazenamentoImagens
from app.services.processador import MAX_TENTATIVAS
from app.utils.imagem import preparar_imagem
from tests.fakes import FakeEstimador, FakeSegmentador
from tests.utilitarios import imagem_jpeg

SENHA = "senha-segura-1"
CAMPOS = {
    "description": "Copa encostando na fiação",
    "latitude": "-29.7603",
    "longitude": "-51.1472",
    "location_accuracy": "8",
    "location_captured_at": "2026-12-16T13:05:12-03:00",
}


def _app(settings, **fakes):
    return criar_app(
        settings,
        segmentador=fakes.get("segmentador") or FakeSegmentador(),
        estimador=fakes.get("estimador") or FakeEstimador(),
    )


def _entrar(app, username, role) -> TestClient:
    """Cria o usuário e devolve um cliente com cookies próprios."""
    app.state.servico_usuarios.criar(
        name=username.title(), username=username, password=SENHA, role=role
    )
    cliente = TestClient(app)
    resposta = cliente.post("/v1/auth/login", json={"username": username, "password": SENHA})
    assert resposta.status_code == 200
    return cliente


@pytest.fixture
def perfis(client):
    return {
        "admin": _entrar(client.app, "admin", "ADMIN"),
        "operador": _entrar(client.app, "operador", "OPERATOR"),
        "ana": _entrar(client.app, "ana", "USER"),
        "bia": _entrar(client.app, "bia", "USER"),
        "anonimo": TestClient(client.app),
    }


def _registrar(cliente, foto=None, **campos):
    dados = {k: v for k, v in {**CAMPOS, **campos}.items() if v is not None}
    return cliente.post(
        "/v1/ocorrencias",
        data=dados,
        files={"foto": ("rua.jpg", foto or imagem_jpeg(800, 600), "image/jpeg")},
    )


def _esperar_analise(cliente, ticket_id):
    for _ in range(200):
        corpo = cliente.get(f"/v1/ocorrencias/{ticket_id}").json()
        if corpo["analysis"]["analysis_status"] in {"COMPLETED", "FAILED"}:
            return corpo
        time.sleep(0.02)
    raise AssertionError("a análise não terminou")


def _arquivos(settings):
    return [p for p in settings.uploads_dir.rglob("*") if p.is_file()]


# --- Autenticação -----------------------------------------------------------


def test_login_sessao_e_logout(perfis):
    ana = perfis["ana"]
    eu = ana.get("/v1/auth/eu")
    assert eu.json()["username"] == "ana"
    assert "password" not in eu.text
    token = ana.cookies["tree2wire_sessao"]

    assert ana.post("/v1/auth/logout").status_code == 204
    # O token é invalidado no servidor, não apenas apagado do navegador.
    copia = TestClient(ana.app, cookies={"tree2wire_sessao": token})
    assert copia.get("/v1/auth/eu").status_code == 401


@pytest.mark.parametrize("username,senha", [("ana", "errada-123"), ("ninguem", SENHA)])
def test_login_invalido_tem_a_mesma_resposta(perfis, username, senha):
    resposta = perfis["anonimo"].post(
        "/v1/auth/login", json={"username": username, "password": senha}
    )
    assert resposta.status_code == 401
    assert resposta.json()["mensagem"] == "Usuário ou senha incorretos."


def test_sessao_expirada(client, perfis, settings):
    with Banco(settings.caminho_banco).transacao() as con:
        con.execute("UPDATE sessions SET expires_at = '2020-01-01T00:00:00Z'")
    assert perfis["ana"].get("/v1/auth/eu").status_code == 401


def test_senha_e_token_nunca_ficam_em_texto_puro(perfis, settings):
    token = perfis["ana"].cookies["tree2wire_sessao"]
    with Banco(settings.caminho_banco).conectar() as con:
        hashes = [r[0] for r in con.execute("SELECT password_hash FROM users")]
        tokens = [r[0] for r in con.execute("SELECT token_hash FROM sessions")]
    assert all(h.startswith("scrypt$") and SENHA not in h for h in hashes)
    assert len(set(hashes)) == len(hashes)
    assert token not in tokens


def test_cookie_seguro_fora_de_desenvolvimento(settings):
    app = _app(settings.model_copy(update={"ambiente": "producao"}))
    with TestClient(app) as cliente:
        app.state.servico_usuarios.criar(
            name="Ana", username="ana", password=SENHA, role="USER"
        )
        cookie = cliente.post(
            "/v1/auth/login", json={"username": "ana", "password": SENHA}
        ).headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_somente_admin_gerencia_usuarios(perfis):
    novo = {"name": "Caio", "username": "Caio.Lima", "password": SENHA, "role": "USER"}
    for perfil, status in (("anonimo", 401), ("ana", 403), ("operador", 403)):
        assert perfis[perfil].get("/v1/usuarios").status_code == status
        assert perfis[perfil].post("/v1/usuarios", json=novo).status_code == status

    criado = perfis["admin"].post("/v1/usuarios", json=novo)
    assert criado.status_code == 201
    assert criado.json()["username"] == "caio.lima"
    assert perfis["admin"].post("/v1/usuarios", json=novo).status_code == 409
    curta = perfis["admin"].post("/v1/usuarios", json={**novo, "password": "123"})
    assert curta.status_code == 422
    assert len(perfis["admin"].get("/v1/usuarios").json()) == 5


# --- Cadastro ---------------------------------------------------------------


def test_registro_completo_ate_a_analise(perfis, settings):
    resposta = _registrar(perfis["ana"])
    assert resposta.status_code == 201, resposta.text
    criada = resposta.json()
    assert criada["status"] == "OPEN"
    assert criada["username"] == "ana"
    assert (criada["latitude"], criada["longitude"]) == (-29.7603, -51.1472)
    assert criada["location_accuracy"] == 8
    assert criada["location_captured_at"] == "2026-12-16T16:05:12Z"

    final = _esperar_analise(perfis["ana"], criada["id"])
    analise = final["analysis"]
    assert analise["analysis_status"] == "COMPLETED"
    assert analise["risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert analise["proximity_status"] in {"NEAR", "MODERATE", "FAR"}
    assert analise["tree_detected"] and analise["pole_detected"] and analise["wires_detected"]
    assert analise["detections"]["imagem"] == {"largura": 800, "altura": 600}
    # O status administrativo não muda sozinho quando a análise termina.
    assert final["status"] == "OPEN"

    for url, tipo in (
        (final["image_url"], "image/jpeg"),
        (final["thumbnail_url"], "image/jpeg"),
        (analise["depth_image_url"], "image/png"),
    ):
        arquivo = perfis["ana"].get(url)
        assert arquivo.status_code == 200
        assert arquivo.headers["content-type"] == tipo
        assert perfis["bia"].get(url).status_code == 404
        assert perfis["anonimo"].get(url).status_code == 401

    with Banco(settings.caminho_banco).conectar() as con:
        caminho = con.execute("SELECT image_path FROM tickets").fetchone()[0]
    assert not caminho.startswith("/") and (settings.uploads_dir / caminho).is_file()


@pytest.mark.parametrize("validada", [False, True])
def test_distancia_so_aparece_quando_validada(settings, validada):
    app = _app(settings.model_copy(update={"distancia_validada": validada}))
    with TestClient(app):
        ana = _entrar(app, "ana", "USER")
        ticket = _esperar_analise(ana, _registrar(ana).json()["id"])
    with Banco(settings.caminho_banco).conectar() as con:
        salva = con.execute(
            "SELECT estimated_distance_meters FROM ticket_analysis"
        ).fetchone()[0]
    assert salva is not None
    exposta = ticket["analysis"]["estimated_distance_meters"]
    assert exposta == (salva if validada else None)


@pytest.mark.parametrize(
    "campos",
    [
        {"latitude": None},
        {"longitude": None},
        {"latitude": "91"},
        {"longitude": "nan"},
        {"location_accuracy": "-1"},
        {"location_captured_at": "ontem"},
        {"description": None},
        {"description": "   "},
        {"description": "x" * 2001},
    ],
)
def test_campos_invalidos(perfis, settings, campos):
    assert _registrar(perfis["ana"], **campos).status_code == 422
    assert _arquivos(settings) == []


def test_precisao_e_horario_sao_opcionais(perfis):
    resposta = _registrar(
        perfis["ana"], location_accuracy=None, location_captured_at=None
    )
    assert resposta.status_code == 201
    assert resposta.json()["location_accuracy"] is None


def test_foto_invalida_grande_ou_ausente(perfis, settings):
    assert _registrar(perfis["ana"], foto=b"nao sou imagem").status_code == 400
    assert _registrar(perfis["ana"], foto=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert perfis["ana"].post("/v1/ocorrencias", data=CAMPOS).status_code == 422
    assert _arquivos(settings) == []


def test_foto_e_removida_se_o_banco_falhar(perfis, settings, monkeypatch):
    def falhar(*args, **kwargs):
        raise RuntimeError("banco indisponível")

    monkeypatch.setattr("app.repositorios.ocorrencias.inserir", falhar)
    with pytest.raises(RuntimeError):
        _registrar(perfis["ana"])
    assert _arquivos(settings) == []


def test_foto_salva_sem_gps_mas_com_focal(settings):
    exif = Image.Exif()
    exif[274] = 6  # rotacionada
    exif[272] = "Celular X"
    exif.get_ifd(0x8769)[41989] = 26
    exif.get_ifd(0x8769)[36867] = "2026:12:16 13:05:12"
    exif.get_ifd(0x8825)[1] = "S"
    armazenamento = ArmazenamentoImagens(settings.uploads_dir)
    original = imagem_jpeg(800, 600, exif=exif)
    chave = armazenamento.salvar_foto(original)
    salvo = armazenamento.caminho(chave).read_bytes()

    with Image.open(io.BytesIO(salvo)) as imagem:
        novo = imagem.getexif()
        assert imagem.size == (600, 800)
        assert not novo.get_ifd(0x8825)
        assert 36867 not in novo.get_ifd(0x8769)
        assert novo[272] == "Celular X"

    def focal(dados):
        preparada = preparar_imagem(
            dados,
            content_type="image/jpeg",
            focal_length_px_app=None,
            device_model=None,
            settings=settings,
        )
        return preparada.focal_origem, preparada.focal_px_work

    assert focal(salvo) == focal(original)
    assert focal(salvo)[0] == "exif"


# --- Consulta e permissões ---------------------------------------------------


def test_visibilidade_por_perfil(perfis):
    da_ana = _registrar(perfis["ana"]).json()["id"]
    da_bia = _registrar(perfis["bia"]).json()["id"]

    def ids(perfil):
        return [o["id"] for o in perfis[perfil].get("/v1/ocorrencias").json()]

    assert ids("ana") == [da_ana]
    assert ids("bia") == [da_bia]
    assert ids("operador") == ids("admin") == [da_bia, da_ana]
    assert perfis["anonimo"].get("/v1/ocorrencias").status_code == 401
    assert perfis["bia"].get(f"/v1/ocorrencias/{da_ana}").status_code == 404
    assert perfis["operador"].get(f"/v1/ocorrencias/{da_ana}").status_code == 200


def test_operador_nao_registra(perfis):
    assert _registrar(perfis["operador"]).status_code == 403
    assert _registrar(perfis["anonimo"]).status_code == 401
    assert _registrar(perfis["admin"]).status_code == 201


def test_alterar_status_e_filtrar(perfis):
    ticket = _registrar(perfis["ana"]).json()["id"]
    url = f"/v1/ocorrencias/{ticket}"

    assert perfis["ana"].patch(url, json={"status": "RESOLVED"}).status_code == 403
    assert perfis["operador"].patch(url, json={"status": "PENDING"}).status_code == 422
    assert perfis["operador"].patch("/v1/ocorrencias/999", json={"status": "OPEN"}).status_code == 404
    alterada = perfis["operador"].patch(url, json={"status": "RESOLVED"})
    assert alterada.json()["status"] == "RESOLVED"

    def total(status):
        return len(perfis["ana"].get("/v1/ocorrencias", params={"status": status}).json())

    assert (total("RESOLVED"), total("OPEN")) == (1, 0)


def test_paginacao(perfis):
    ids = [_registrar(perfis["ana"]).json()["id"] for _ in range(3)]
    primeira = perfis["ana"].get("/v1/ocorrencias", params={"limite": 2}).json()
    segunda = perfis["ana"].get(
        "/v1/ocorrencias", params={"limite": 2, "antes_de": primeira[-1]["id"]}
    ).json()
    assert [o["id"] for o in primeira + segunda] == ids[::-1]


def test_somente_admin_exclui_e_apaga_as_imagens(perfis, settings):
    ticket = _registrar(perfis["ana"]).json()["id"]
    _esperar_analise(perfis["ana"], ticket)
    url = f"/v1/ocorrencias/{ticket}"
    assert len(_arquivos(settings)) == 3

    assert perfis["ana"].delete(url).status_code == 403
    assert perfis["operador"].delete(url).status_code == 403
    assert perfis["admin"].delete(url).status_code == 204
    assert perfis["ana"].get(url).status_code == 404
    assert _arquivos(settings) == []


# --- Processamento ------------------------------------------------------------


def test_falha_do_modelo_vira_failed_sem_afetar_a_ocorrencia(settings):
    app = _app(settings, segmentador=FakeSegmentador(erro=RuntimeError("modelo")))
    with TestClient(app):
        ana = _entrar(app, "ana", "USER")
        ticket = _esperar_analise(ana, _registrar(ana).json()["id"])
    assert ticket["status"] == "OPEN"
    assert ticket["analysis"]["analysis_status"] == "FAILED"
    assert ticket["analysis"]["risk_level"] is None
    assert ticket["analysis"]["tree_detected"] is None


def test_sem_fio_a_analise_conclui_como_indeterminada(settings):
    app = _app(settings, segmentador=FakeSegmentador(papeis=("vegetacao",)))
    with TestClient(app):
        ana = _entrar(app, "ana", "USER")
        analise = _esperar_analise(ana, _registrar(ana).json()["id"])["analysis"]
    assert analise["analysis_status"] == "COMPLETED"
    assert analise["risk_level"] == "UNDETERMINED"
    assert (analise["tree_detected"], analise["wires_detected"]) == (True, False)


def test_dados_persistem_e_pendentes_sao_processadas_apos_reinicio(settings):
    """Sem modelos, registra como PENDING; ao reiniciar com modelos, processa."""
    sem_modelos = criar_app(settings.model_copy(update={"analise_habilitada": False}))
    with TestClient(sem_modelos) as cliente:
        assert cliente.get("/health").status_code == 200
        avulsa = cliente.post(
            "/v1/analisar",
            headers={"X-API-Key": "chave-de-teste-123"},
            files={"file": ("a.jpg", imagem_jpeg(64, 64), "image/jpeg")},
        )
        assert avulsa.status_code == 503
        ana = _entrar(sem_modelos, "ana", "USER")
        ticket = _registrar(ana).json()["id"]
        sessao = dict(ana.cookies)

    with TestClient(_app(settings), cookies=sessao) as cliente:
        final = _esperar_analise(cliente, ticket)
    assert final["analysis"]["analysis_status"] == "COMPLETED"


@pytest.mark.parametrize(
    ("tentativas", "esperado"), [(1, "COMPLETED"), (MAX_TENTATIVAS, "FAILED")]
)
def test_processamento_interrompido_tem_tentativas_limitadas(
    settings, tentativas, esperado
):
    sem_modelos = criar_app(settings.model_copy(update={"analise_habilitada": False}))
    with TestClient(sem_modelos):
        ana = _entrar(sem_modelos, "ana", "USER")
        ticket = _registrar(ana).json()["id"]
        sessao = dict(ana.cookies)
    with Banco(settings.caminho_banco).transacao() as con:
        con.execute(
            "UPDATE ticket_analysis SET analysis_status = 'PROCESSING', attempts = ?",
            (tentativas,),
        )
    with TestClient(_app(settings), cookies=sessao) as cliente:
        assert _esperar_analise(cliente, ticket)["analysis"]["analysis_status"] == esperado


def test_chave_de_imagem_nao_escapa_do_armazenamento(settings):
    with pytest.raises(ValueError):
        ArmazenamentoImagens(settings.uploads_dir).caminho("../segredo.txt")


def test_database_url_invalida(settings):
    with pytest.raises(ValueError, match="DATABASE_URL"):
        type(settings)(_env_file=None, **{**settings.model_dump(), "database_url": "postgres://x"})
