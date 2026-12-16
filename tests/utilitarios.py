"""Utilitários compartilhados dos testes."""

from __future__ import annotations

import io

from PIL import Image


def imagem_jpeg(
    largura: int = 1600,
    altura: int = 1200,
    *,
    exif: Image.Exif | None = None,
    formato: str = "JPEG",
) -> bytes:
    imagem = Image.new("RGB", (largura, altura), (90, 140, 80))
    buffer = io.BytesIO()
    kwargs = {"format": formato}
    if exif is not None:
        kwargs["exif"] = exif
    imagem.save(buffer, **kwargs)
    return buffer.getvalue()


def exif_focal_35mm(valor: int = 50) -> Image.Exif:
    exif = Image.Exif()
    exif[41989] = valor  # FocalLengthIn35mmFilm
    return exif
