from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.fabrica import criar_app
from tests.fakes import FakeEstimador, FakeSegmentador
from tests.utilitarios import exif_focal_35mm, imagem_jpeg


def _post(client: TestClient, headers: dict[str, str], **extra):
    dados = {"focal_length_px": "800"}
    dados.update(extra.pop("data", {}))
    return client.post(
        "/v1/analisar",
        headers=headers,
        files={"file": ("foto.jpg", extra.pop("foto"), "image/jpeg")},
        data=dados,
        **extra,
    )


def test_health(client: TestClient):
    resposta = client.get("/health")
    assert resposta.status_code == 200
    assert resposta.json() == {
        "status": "ok",
        "device": "cpu",
        "depth_model": "depth_pro",
    }


def test_analisar_exige_api_key(client: TestClient, foto: bytes):
    sem_chave = client.post(
        "/v1/analisar",
        files={"file": ("foto.jpg", foto, "image/jpeg")},
    )
    assert sem_chave.status_code == 401
    assert sem_chave.json()["erro"] == "nao_autorizado"

    chave_errada = client.post(
        "/v1/analisar",
        headers={"X-API-Key": "errada"},
        files={"file": ("foto.jpg", foto, "image/jpeg")},
    )
    assert chave_errada.status_code == 401


def test_contrato_completo(
    client: TestClient, headers: dict[str, str], foto: bytes
):
    resposta = _post(client, headers, foto=foto)
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()

    assert set(corpo) == {
        "id_analise",
        "risco",
        "distancia_min_m",
        "incerteza_m",
        "confianca",
        "deteccoes",
        "imagem",
        "focal_origem",
        "modelo_profundidade",
        "dispositivo",
        "tempo_ms",
        "avisos",
        "aviso_seguranca",
        "imagem_profundidade",
    }
    assert corpo["imagem_profundidade"] is None
    uuid.UUID(corpo["id_analise"])
    assert corpo["risco"] in {"baixo", "medio", "alto", "indeterminado"}
    assert corpo["risco"] != "indeterminado"
    assert corpo["distancia_min_m"] is not None
    assert corpo["distancia_min_m"] >= 0
    assert corpo["incerteza_m"] is not None
    assert 0 <= corpo["confianca"] <= 1
    assert corpo["imagem"] == {"largura": 1600, "altura": 1200}
    assert corpo["focal_origem"] == "app"
    assert corpo["modelo_profundidade"] == "depth_pro"
    assert corpo["dispositivo"] == "cpu"
    assert set(corpo["deteccoes"]) == {"vegetacao", "fio", "poste"}
    assert corpo["deteccoes"]["vegetacao"]
    assert corpo["deteccoes"]["fio"]
    assert corpo["deteccoes"]["poste"]
    assert all(
        0 <= x <= 1599 and 0 <= y <= 1199
        for det in corpo["deteccoes"]["vegetacao"]
        for x, y in det["poligono"]
    )
    assert corpo["tempo_ms"]["total"] >= 0
    assert all(
        isinstance(corpo["tempo_ms"][campo], int)
        for campo in ("segmentacao", "profundidade", "geometria", "total")
    )
    assert "Não se aproxime da rede elétrica" in corpo["aviso_seguranca"]


def test_poligonos_usam_escala_da_imagem_original(
    client: TestClient, headers: dict[str, str]
):
    foto = imagem_jpeg(2000, 1000)
    resposta = _post(client, headers, foto=foto)
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["imagem"] == {"largura": 2000, "altura": 1000}
    max_x = max(
        x for det in corpo["deteccoes"]["vegetacao"] for x, _ in det["poligono"]
    )
    # A imagem de trabalho tem 1280 px; 0.46 * 1280 = 589. Coordenadas
    # originais precisam estar bem acima disso (fator 1.5625).
    assert max_x > 700


def test_focal_origem_exif(settings: Settings, headers: dict[str, str]):
    foto = imagem_jpeg(1600, 1200, exif=exif_focal_35mm(50))
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    assert resposta.json()["focal_origem"] == "exif"
    assert "focal_exif_35mm_aproximada" in resposta.json()["avisos"]


def test_focal_estimada_pelo_modelo_penaliza_confianca(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(focal_px=500.0),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["focal_origem"] == "estimada_pelo_modelo"
    assert corpo["confianca"] == 0.63


def test_sem_fio_e_indeterminado_sem_estimar_profundidade(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    estimador = FakeEstimador()
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(papeis=("vegetacao", "poste")),
        estimador=estimador,
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["risco"] == "indeterminado"
    assert corpo["distancia_min_m"] is None
    assert corpo["incerteza_m"] is None
    assert corpo["confianca"] == 0.0
    assert "fio_ausente" in corpo["avisos"]
    assert corpo["deteccoes"]["vegetacao"]
    assert corpo["deteccoes"]["fio"] == []
    assert estimador.chamadas == 0


def test_sem_vegetacao_e_indeterminado(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(papeis=("fio", "poste")),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["risco"] == "indeterminado"
    assert "vegetacao_ausente" in corpo["avisos"]


def test_sem_focal_disponivel_vira_indeterminado(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(focal_px=None),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["risco"] == "indeterminado"
    assert corpo["distancia_min_m"] is None
    assert corpo["incerteza_m"] is None
    assert corpo["focal_origem"] == "indisponivel"
    assert "focal_ausente" in corpo["avisos"]


def test_falha_de_profundidade_vira_indeterminado(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(erro=RuntimeError("falha simulada")),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["risco"] == "indeterminado"
    assert corpo["distancia_min_m"] is None
    assert "falha_profundidade" in corpo["avisos"]
    assert corpo["deteccoes"]["vegetacao"]


def test_profundidade_nao_metrica_vira_indeterminado(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(metrica=False),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    assert "profundidade_nao_metrica" in resposta.json()["avisos"]


def test_falha_de_segmentacao_vira_indeterminado(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(erro=RuntimeError("falha simulada")),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["risco"] == "indeterminado"
    assert corpo["deteccoes"] == {"vegetacao": [], "fio": [], "poste": []}
    assert "falha_segmentacao" in corpo["avisos"]


def test_imagem_invalida_retorna_400(client: TestClient, headers: dict[str, str]):
    resposta = client.post(
        "/v1/analisar",
        headers=headers,
        files={"file": ("foto.jpg", b"nao-e-imagem", "image/jpeg")},
    )
    assert resposta.status_code == 400
    assert resposta.json()["erro"] == "imagem_invalida"


def test_arquivo_grande_retorna_413(
    settings: Settings, headers: dict[str, str]
):
    settings_pequena = settings.model_copy(update={"max_upload_mb": 0.01})
    app = criar_app(
        settings_pequena,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={
                "file": ("foto.jpg", b"x" * 20_000, "image/jpeg"),
            },
        )
    assert resposta.status_code == 413
    assert resposta.json()["erro"] == "arquivo_muito_grande"


def test_parametros_invalidos_retornam_422(
    client: TestClient, headers: dict[str, str], foto: bytes
):
    latitude = client.post(
        "/v1/analisar",
        headers=headers,
        files={"file": ("foto.jpg", foto, "image/jpeg")},
        data={"latitude": "95"},
    )
    assert latitude.status_code == 422
    assert latitude.json()["erro"] == "parametros_invalidos"

    focal = client.post(
        "/v1/analisar",
        headers=headers,
        files={"file": ("foto.jpg", foto, "image/jpeg")},
        data={"focal_length_px": "-10"},
    )
    assert focal.status_code == 422

    sem_arquivo = client.post("/v1/analisar", headers=headers)
    assert sem_arquivo.status_code == 422


def test_503_quando_modelos_nao_estao_prontos(
    client: TestClient, headers: dict[str, str], foto: bytes
):
    client.app.state.prontos = False
    resposta = client.post(
        "/v1/analisar",
        headers=headers,
        files={"file": ("foto.jpg", foto, "image/jpeg")},
    )
    assert resposta.status_code == 503
    assert resposta.json()["erro"] == "modelo_indisponivel"
    assert client.get("/health").status_code == 503


def test_salvar_imagens_sem_exif(
    settings: Settings, headers: dict[str, str], foto: bytes, tmp_path: Path
):
    destino = tmp_path / "imagens"
    settings_salvar = settings.model_copy(
        update={"salvar_imagens": True, "dir_imagens": destino}
    )
    app = criar_app(
        settings_salvar,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resposta = client.post(
            "/v1/analisar",
            headers=headers,
            files={"file": ("foto.jpg", foto, "image/jpeg")},
        )
    assert resposta.status_code == 200
    arquivos = list(destino.rglob("*.jpg"))
    assert len(arquivos) == 1
    from PIL import Image

    with Image.open(arquivos[0]) as salva:
        assert not salva.getexif()


def test_perfil_padrao_e_adm(
    settings: Settings, headers: dict[str, str]
):
    settings_adm = settings.model_copy(
        update={"api_key_admin": SecretStr("chave-adm-secreta-999")}
    )
    app = criar_app(
        settings_adm,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        sem_chave = client.get("/v1/perfil")
        assert sem_chave.status_code == 401

        padrao = client.get("/v1/perfil", headers=headers)
        assert padrao.status_code == 200
        assert padrao.json() == {"perfil": "padrao", "eh_adm": False}

        adm = client.get(
            "/v1/perfil", headers={"X-API-Key": "chave-adm-secreta-999"}
        )
        assert adm.status_code == 200
        assert adm.json() == {"perfil": "adm", "eh_adm": True}


def test_imagem_depth_pro_retornada_apenas_para_adm(
    settings: Settings, headers: dict[str, str], foto: bytes
):
    settings_adm = settings.model_copy(
        update={"api_key_admin": SecretStr("chave-adm-secreta-999")}
    )
    app = criar_app(
        settings_adm,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as client:
        resp_padrao = _post(client, headers, foto=foto)
        assert resp_padrao.status_code == 200
        assert resp_padrao.json()["imagem_profundidade"] is None

        resp_adm = _post(
            client, {"X-API-Key": "chave-adm-secreta-999"}, foto=foto
        )
        assert resp_adm.status_code == 200
        mapa = resp_adm.json()["imagem_profundidade"]
        assert mapa is not None
        assert mapa["data_url"].startswith("data:image/png;base64,")
        assert mapa["largura"] == 1280
        assert mapa["altura"] == 960
        assert mapa["escala"] == "inversa_turbo"
        assert mapa["profundidade_min_m"] == 5.0
        assert mapa["profundidade_max_m"] == 5.0
