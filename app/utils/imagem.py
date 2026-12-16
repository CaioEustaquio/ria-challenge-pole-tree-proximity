"""Decodificação, orientação, redimensionamento e leitura de focal do EXIF."""

from __future__ import annotations

import base64
import io
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import Settings
from app.erros import ErroImagemInvalida

LOGGER = logging.getLogger(__name__)

# Limite de proteção contra imagens-bomba (antes do resize de trabalho).
Image.MAX_IMAGE_PIXELS = 80_000_000

TIPOS_MIME = {"image/jpeg", "image/jpg", "image/png"}
FORMATOS = {"JPEG", "PNG"}
DIAGONAL_35MM_MM = math.hypot(36.0, 24.0)  # 43.2666...


@dataclass
class ImagemPreparada:
    rgb: np.ndarray
    largura_original: int
    altura_original: int
    largura: int
    altura: int
    escala_x: float
    escala_y: float
    focal_px_work: float | None
    focal_origem: str | None
    formato: str
    avisos: list[str] = field(default_factory=list)


def _normalizar_content_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _float_exif(valor: object) -> float | None:
    try:
        if valor is None:
            return None
        if isinstance(valor, tuple) and len(valor) == 2:
            numerador, denominador = valor
            if denominador == 0:
                return None
            return float(numerador) / float(denominador)
        return float(valor)  # type: ignore[arg-type]
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _ler_tag_exif(exif: Image.Exif, tag: int) -> object:
    try:
        valor = exif.get(tag)
        if valor is not None:
            return valor
        return exif.get_ifd(0x8769).get(tag)
    except Exception:  # EXIF malformado não deve derrubar a requisição
        return None


def _modelo_exif(exif: Image.Exif) -> str | None:
    try:
        fabricante = str(exif.get(271) or "").strip()
        modelo = str(exif.get(272) or "").strip()
        combinado = " ".join(parte for parte in (fabricante, modelo) if parte)
        return combinado or None
    except Exception:
        return None


def _focal_exif(
    exif: Image.Exif,
    *,
    largura_original: int,
    altura_original: int,
    device_model: str | None,
    settings: Settings,
    avisos: list[str],
) -> float | None:
    f35 = _float_exif(_ler_tag_exif(exif, 41989))  # FocalLengthIn35mmFilm
    if f35 is not None and 0 < f35 < 10_000:
        diagonal = math.hypot(largura_original, altura_original)
        focal = f35 * diagonal / DIAGONAL_35MM_MM
        avisos.append("focal_exif_35mm_aproximada")
        return focal

    focal_mm = _float_exif(_ler_tag_exif(exif, 37386))  # FocalLength (mm)
    modelo = device_model or _modelo_exif(exif)
    if focal_mm is not None and 0 < focal_mm < 10_000:
        largura_sensor = settings.largura_sensor_mm(modelo)
        if largura_sensor:
            avisos.append("focal_exif_sensor_aproximada")
            return focal_mm * largura_original / largura_sensor
        avisos.append("focal_exif_sem_sensor")
    return None


def preparar_imagem(
    dados: bytes,
    *,
    content_type: str | None,
    focal_length_px_app: float | None,
    device_model: str | None,
    settings: Settings,
) -> ImagemPreparada:
    """Valida, orienta, redimensiona e deriva a focal da imagem."""
    if not dados:
        raise ErroImagemInvalida("Arquivo vazio.")

    mime = _normalizar_content_type(content_type)
    if mime and mime not in TIPOS_MIME:
        raise ErroImagemInvalida(
            f"Content-Type {mime!r} não suportado. Envie image/jpeg ou image/png."
        )

    try:
        with Image.open(io.BytesIO(dados)) as original:
            original.load()
            formato = (original.format or "").upper()
            if formato not in FORMATOS:
                raise ErroImagemInvalida(
                    f"Formato real {formato or 'desconhecido'!r} não suportado. "
                    "Use JPEG ou PNG."
                )
            if original.width * original.height > Image.MAX_IMAGE_PIXELS:
                raise ErroImagemInvalida(
                    "Imagem com resolução excessiva para processamento."
                )
            if original.width < 16 or original.height < 16:
                raise ErroImagemInvalida(
                    "Imagem muito pequena (mínimo 16x16 pixels)."
                )

            exif = original.getexif()
            orientacao = exif.get(274, 1)
            imagem = ImageOps.exif_transpose(original)
            avisos: list[str] = []
            if orientacao not in (None, 0, 1):
                avisos.append("orientacao_exif_aplicada")

            largura_original, altura_original = imagem.size
            if imagem.mode in {"RGBA", "LA", "PA"} or (
                imagem.mode == "P" and "transparency" in imagem.info
            ):
                fundo = Image.new("RGBA", imagem.size, (255, 255, 255, 255))
                imagem = Image.alpha_composite(fundo, imagem.convert("RGBA"))
            imagem = imagem.convert("RGB")

            lado_maior = max(largura_original, altura_original)
            if lado_maior > settings.max_image_side:
                fator = settings.max_image_side / lado_maior
                novo_tamanho = (
                    max(1, int(round(largura_original * fator))),
                    max(1, int(round(altura_original * fator))),
                )
                imagem = imagem.resize(novo_tamanho, Image.Resampling.LANCZOS)
                avisos.append("imagem_redimensionada")

            largura, altura = imagem.size
            escala_x = largura_original / largura
            escala_y = altura_original / altura
            rgb = np.asarray(imagem, dtype=np.uint8)
    except ErroImagemInvalida:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ErroImagemInvalida(
            "Arquivo não é uma imagem JPEG/PNG válida ou está corrompido."
        ) from exc
    except Image.DecompressionBombError as exc:  # pragma: no cover - Pillow antigo
        raise ErroImagemInvalida("Imagem com resolução excessiva.") from exc

    focal_px_work: float | None = None
    focal_origem: str | None = None

    if focal_length_px_app is not None:
        if not math.isfinite(focal_length_px_app) or not (
            0 < focal_length_px_app <= 1e7
        ):
            from app.erros import ErroParametros

            raise ErroParametros(
                "focal_length_px deve ser um número finito entre 0 e 1e7."
            )
        focal_px_work = focal_length_px_app / escala_x
        focal_origem = "app"
    else:
        focal_original = _focal_exif(
            exif,
            largura_original=largura_original,
            altura_original=altura_original,
            device_model=device_model,
            settings=settings,
            avisos=avisos,
        )
        if focal_original is not None and math.isfinite(focal_original) and (
            focal_original > 1
        ):
            focal_px_work = focal_original / escala_x
            focal_origem = "exif"
        elif focal_original is not None:
            avisos.append("focal_exif_invalida")

    if focal_px_work is not None and not (
        0.1 < focal_px_work < 1e7
    ):  # pragma: no cover - guarda defensiva
        avisos.append("focal_fora_da_faixa")
        focal_px_work = None
        focal_origem = None

    return ImagemPreparada(
        rgb=rgb,
        largura_original=largura_original,
        altura_original=altura_original,
        largura=largura,
        altura=altura,
        escala_x=escala_x,
        escala_y=escala_y,
        focal_px_work=focal_px_work,
        focal_origem=focal_origem,
        formato=formato,
        avisos=avisos,
    )


@dataclass(frozen=True)
class MapaProfundidadeRenderizado:
    data_url: str
    largura: int
    altura: int
    profundidade_min_m: float
    profundidade_max_m: float
    escala: str = "inversa_turbo"


def renderizar_mapa_profundidade(
    profundidade_m: np.ndarray,
    *,
    z_min: float = 0.05,
    z_max: float = 200.0,
) -> MapaProfundidadeRenderizado | None:
    """Converte a matriz métrica do Depth Pro em PNG colorido (base64 data URL)."""
    if profundidade_m.ndim != 2 or profundidade_m.size == 0:
        return None

    validos = (
        np.isfinite(profundidade_m)
        & (profundidade_m >= z_min)
        & (profundidade_m <= z_max)
    )
    if not np.any(validos):
        validos = np.isfinite(profundidade_m) & (profundidade_m > 0)
    if not np.any(validos):
        return None

    valores = profundidade_m[validos].astype(np.float64, copy=False)
    p_min = float(np.percentile(valores, 2))
    p_max = float(np.percentile(valores, 98))
    if not math.isfinite(p_min) or not math.isfinite(p_max) or p_min <= 0:
        return None

    if p_max <= p_min or math.isclose(p_max, p_min, rel_tol=1e-6, abs_tol=1e-6):
        norm = np.full(profundidade_m.shape, 0.5, dtype=np.float32)
        p_min = float(np.min(valores))
        p_max = float(np.max(valores))
    else:
        recortado = np.clip(profundidade_m.astype(np.float64, copy=False), p_min, p_max)
        inversa = 1.0 / np.where(validos, recortado, p_max)
        inv_min = 1.0 / p_max
        inv_max = 1.0 / p_min
        norm = ((inversa - inv_min) / (inv_max - inv_min)).astype(np.float32)

    indices = np.clip(np.round(norm * 255.0), 0, 255).astype(np.uint8)
    colorido_bgr = cv2.applyColorMap(indices, cv2.COLORMAP_TURBO)
    if not np.all(validos):
        colorido_bgr[~validos] = (42, 23, 15)

    ok, buffer = cv2.imencode(".png", colorido_bgr)
    if not ok:
        return None

    b64 = base64.b64encode(buffer.tobytes()).decode("ascii")
    altura, largura = profundidade_m.shape[:2]
    return MapaProfundidadeRenderizado(
        data_url=f"data:image/png;base64,{b64}",
        largura=int(largura),
        altura=int(altura),
        profundidade_min_m=round(p_min, 2),
        profundidade_max_m=round(p_max, 2),
    )


def salvar_imagem_sem_exif(
    dados: bytes,
    *,
    id_analise: str,
    diretorio: Path,
) -> Path:
    """Salva uma cópia sem EXIF (LGPD). Mantém rostos/placas visíveis."""
    with Image.open(io.BytesIO(dados)) as original:
        imagem = ImageOps.exif_transpose(original)
        if imagem.mode != "RGB":
            if imagem.mode in {"RGBA", "LA", "PA"}:
                fundo = Image.new("RGBA", imagem.size, (255, 255, 255, 255))
                imagem = Image.alpha_composite(fundo, imagem.convert("RGBA"))
            imagem = imagem.convert("RGB")
        destino = (
            Path(diretorio)
            / datetime.now().strftime("%Y/%m/%d")
            / f"{id_analise}.jpg"
        )
        destino.parent.mkdir(parents=True, exist_ok=True)
        imagem.save(destino, format="JPEG", quality=90, optimize=True)
        return destino
