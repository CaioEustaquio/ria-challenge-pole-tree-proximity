"""Armazenamento de imagens em disco, fora do banco.

O banco guarda apenas chaves relativas a UPLOADS_DIR (ex.: ``2026/12/<uuid>.jpg``),
então a pasta pode mudar de lugar sem invalidar os registros.
"""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageOps

# Só o necessário para a análise obter a focal: fabricante, modelo e focais.
# GPS, data e demais metadados são descartados (LGPD).
_EXIF_PRESERVADO = (271, 272)
_EXIF_FOCAL = (37386, 41989)
_IFD_EXIF = 0x8769
_LADO_MINIATURA = 320


def _exif_minimo(original: Image.Image) -> Image.Exif:
    novo = Image.Exif()
    try:
        exif = original.getexif()
        focal = exif.get_ifd(_IFD_EXIF)
        for tag in _EXIF_PRESERVADO:
            if exif.get(tag) is not None:
                novo[tag] = exif[tag]
        for tag in _EXIF_FOCAL:
            valor = focal.get(tag, exif.get(tag))
            if valor is not None:
                novo.get_ifd(_IFD_EXIF)[tag] = valor
        novo.tobytes()
    except Exception:  # EXIF malformado não deve impedir o registro
        return Image.Exif()
    return novo


def _para_rgb(imagem: Image.Image) -> Image.Image:
    if imagem.mode in {"RGBA", "LA", "PA"} or "transparency" in imagem.info:
        fundo = Image.new("RGBA", imagem.size, (255, 255, 255, 255))
        imagem = Image.alpha_composite(fundo, imagem.convert("RGBA"))
    return imagem.convert("RGB")


class ArmazenamentoImagens:
    def __init__(self, raiz: Path) -> None:
        self._raiz = raiz.resolve()

    def preparar(self) -> None:
        self._raiz.mkdir(parents=True, exist_ok=True)

    def caminho(self, chave: str) -> Path:
        caminho = (self._raiz / chave).resolve()
        if not caminho.is_relative_to(self._raiz):
            raise ValueError(f"Chave de imagem fora do armazenamento: {chave!r}")
        return caminho

    @staticmethod
    def chave_miniatura(chave: str) -> str:
        return str(Path(chave).with_suffix(".mini.jpg"))

    def salvar_foto(self, dados: bytes) -> str:
        """Regrava a foto já validada, orientada e sem metadados pessoais."""
        chave = f"{datetime.now(UTC):%Y/%m}/{uuid.uuid4().hex}.jpg"
        destino = self.caminho(chave)
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            with Image.open(io.BytesIO(dados)) as original:
                exif = _exif_minimo(original)
                imagem = _para_rgb(ImageOps.exif_transpose(original))
                imagem.save(destino, format="JPEG", quality=92, exif=exif)
            imagem.thumbnail((_LADO_MINIATURA, _LADO_MINIATURA))
            # info pode carregar o EXIF original; a miniatura sai sem nenhum.
            imagem.info.clear()
            imagem.save(
                self.caminho(self.chave_miniatura(chave)), format="JPEG", quality=80
            )
        except BaseException:
            self.apagar_foto(chave)
            raise
        return chave

    def salvar_profundidade(self, chave_foto: str, png: bytes) -> str:
        chave = str(Path(chave_foto).with_suffix(".profundidade.png"))
        self.caminho(chave).write_bytes(png)
        return chave

    def apagar_foto(self, chave: str) -> None:
        """Remove a foto e tudo que foi derivado dela."""
        for derivado in (
            chave,
            self.chave_miniatura(chave),
            str(Path(chave).with_suffix(".profundidade.png")),
        ):
            self.caminho(derivado).unlink(missing_ok=True)
