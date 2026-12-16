from __future__ import annotations

import base64
import io
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.config import Settings
from app.erros import ErroImagemInvalida, ErroParametros
from app.utils.imagem import (
    preparar_imagem,
    renderizar_mapa_profundidade,
    salvar_imagem_sem_exif,
)
from tests.utilitarios import exif_focal_35mm, imagem_jpeg


def test_redimensiona_e_escala_focal_app(settings: Settings):
    dados = imagem_jpeg(2000, 1000)
    imagem = preparar_imagem(
        dados,
        content_type="image/jpeg",
        focal_length_px_app=1000.0,
        device_model=None,
        settings=settings,
    )
    assert (imagem.largura, imagem.altura) == (1280, 640)
    assert imagem.escala_x == pytest.approx(2000 / 1280)
    assert imagem.escala_y == pytest.approx(1000 / 640)
    assert imagem.focal_px_work == pytest.approx(1000 / (2000 / 1280))
    assert imagem.focal_origem == "app"
    assert "imagem_redimensionada" in imagem.avisos


def test_focal_do_exif_35mm(settings: Settings):
    dados = imagem_jpeg(4000, 3000, exif=exif_focal_35mm(26))
    imagem = preparar_imagem(
        dados,
        content_type="image/jpeg",
        focal_length_px_app=None,
        device_model=None,
        settings=settings,
    )
    diagonal = math.hypot(4000, 3000)
    esperado_original = 26 * diagonal / math.hypot(36, 24)
    assert imagem.focal_origem == "exif"
    assert imagem.focal_px_work == pytest.approx(
        esperado_original / imagem.escala_x
    )
    assert "focal_exif_35mm_aproximada" in imagem.avisos


def test_focal_do_exif_com_tabela_de_sensor(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        api_key="chave-de-teste-123",
        yolo_pesos=tmp_path / "a.pt",
        yolo_classes={"tree": "vegetacao", "wires": "fio"},
        depth_checkpoint=tmp_path / "d.pt",
        risco_limiar_alto_m=1.0,
        risco_limiar_medio_m=2.0,
        erro_relativo_profundidade=0.1,
        sensor_widths={"iPhone 15": 9.8},
        max_image_side=4000,
    )
    exif = Image.Exif()
    exif[37386] = 4.25  # FocalLength (mm)
    dados = imagem_jpeg(4000, 3000, exif=exif)
    imagem = preparar_imagem(
        dados,
        content_type="image/jpeg",
        focal_length_px_app=None,
        device_model="iPhone 15",
        settings=settings,
    )
    assert imagem.focal_origem == "exif"
    assert imagem.focal_px_work == pytest.approx(4.25 * 4000 / 9.8)
    assert "focal_exif_sensor_aproximada" in imagem.avisos


def test_sem_focal_deixa_modelo_estimar(settings: Settings):
    dados = imagem_jpeg(800, 600)
    imagem = preparar_imagem(
        dados,
        content_type="image/jpeg",
        focal_length_px_app=None,
        device_model=None,
        settings=settings,
    )
    assert imagem.focal_px_work is None
    assert imagem.focal_origem is None


def test_orientacao_exif_e_aplicada(settings: Settings):
    exif = Image.Exif()
    exif[274] = 6  # gira 90°
    dados = imagem_jpeg(400, 200, exif=exif)
    imagem = preparar_imagem(
        dados,
        content_type="image/jpeg",
        focal_length_px_app=None,
        device_model=None,
        settings=settings,
    )
    assert (imagem.largura_original, imagem.altura_original) == (200, 400)
    assert (imagem.largura, imagem.altura) == (200, 400)
    assert "orientacao_exif_aplicada" in imagem.avisos


def test_png_com_alpha_vira_rgb(settings: Settings):
    dados = imagem_jpeg(100, 100, formato="PNG")
    imagem = preparar_imagem(
        dados,
        content_type="image/png",
        focal_length_px_app=None,
        device_model=None,
        settings=settings,
    )
    assert imagem.rgb.shape == (100, 100, 3)
    assert imagem.rgb.dtype.name == "uint8"


@pytest.mark.parametrize(
    ("dados", "content_type", "mensagem"),
    [
        (b"nao-e-imagem", "image/jpeg", "não é uma imagem"),
        (imagem_jpeg(100, 100), "text/plain", "não suportado"),
        (b"", "image/jpeg", "vazio"),
    ],
)
def test_imagens_invalidas(
    settings: Settings, dados: bytes, content_type: str, mensagem: str
):
    with pytest.raises(ErroImagemInvalida, match=mensagem):
        preparar_imagem(
            dados,
            content_type=content_type,
            focal_length_px_app=None,
            device_model=None,
            settings=settings,
        )


def test_imagem_muito_pequena_falha(settings: Settings):
    with pytest.raises(ErroImagemInvalida, match="muito pequena"):
        preparar_imagem(
            imagem_jpeg(8, 8),
            content_type="image/jpeg",
            focal_length_px_app=None,
            device_model=None,
            settings=settings,
        )


@pytest.mark.parametrize("focal", [0, -1, float("nan"), float("inf")])
def test_focal_app_invalida_falha(settings: Settings, focal: float):
    with pytest.raises(ErroParametros):
        preparar_imagem(
            imagem_jpeg(100, 100),
            content_type="image/jpeg",
            focal_length_px_app=focal,
            device_model=None,
            settings=settings,
        )


def test_salvar_imagem_remove_exif(settings: Settings, tmp_path: Path):
    exif = exif_focal_35mm(26)
    exif[34853] = {1: "N"}  # GPS IFD fictício
    dados = imagem_jpeg(300, 200, exif=exif)
    destino = salvar_imagem_sem_exif(
        dados, id_analise="abc-123", diretorio=tmp_path / "imagens"
    )
    assert destino.is_file()
    with Image.open(destino) as salva:
        assert salva.size == (300, 200)
        assert not salva.getexif()


def test_renderizar_mapa_profundidade_gera_png_valido():
    profundidade = np.linspace(1.5, 25.0, 20 * 30, dtype=np.float32).reshape(20, 30)
    profundidade[0, 0] = np.nan

    mapa = renderizar_mapa_profundidade(profundidade)

    assert mapa is not None
    assert (mapa.largura, mapa.altura) == (30, 20)
    assert mapa.profundidade_min_m < mapa.profundidade_max_m
    assert mapa.escala == "inversa_turbo"
    assert mapa.data_url.startswith("data:image/png;base64,")

    bruto = base64.b64decode(mapa.data_url.split(",", 1)[1])
    with Image.open(io.BytesIO(bruto)) as img:
        assert img.format == "PNG"
        assert img.size == (30, 20)


def test_renderizar_mapa_profundidade_uniforme_e_invalido():
    uniforme = np.full((12, 16), 5.0, dtype=np.float32)
    mapa = renderizar_mapa_profundidade(uniforme)
    assert mapa is not None
    assert mapa.profundidade_min_m == 5.0
    assert mapa.profundidade_max_m == 5.0

    invalida = np.full((8, 8), np.nan, dtype=np.float32)
    assert renderizar_mapa_profundidade(invalida) is None
