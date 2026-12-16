"""Dublês de teste para segmentação e profundidade."""

from __future__ import annotations

from typing import Any

import numpy as np

from app.services.profundidade.base import ResultadoProfundidade
from app.services.segmentacao import (
    DeteccaoSegmentada,
    ResultadoSegmentacao,
    extrair_poligono,
)


class FakeSegmentador:
    dispositivo = "cpu"
    nome = "fake-seg"

    def __init__(
        self,
        *,
        papeis: tuple[str, ...] = ("vegetacao", "fio", "poste"),
        erro: Exception | None = None,
        score: float = 0.9,
    ) -> None:
        self.papeis = papeis
        self.erro = erro
        self.score = score
        self.chamadas = 0

    def carregar(self) -> None:
        return None

    def _mascara_papel(
        self, papel: str, altura: int, largura: int
    ) -> np.ndarray | None:
        mask = np.zeros((altura, largura), dtype=bool)
        if papel == "vegetacao":
            y0, y1 = int(altura * 0.40), int(altura * 0.72)
            x0, x1 = int(largura * 0.08), int(largura * 0.46)
        elif papel == "fio":
            y0, y1 = int(altura * 0.30), int(altura * 0.33)
            x0, x1 = int(largura * 0.52), int(largura * 0.92)
        elif papel == "poste":
            y0, y1 = int(altura * 0.28), int(altura * 0.82)
            x0, x1 = int(largura * 0.94), int(largura * 0.97)
        else:
            return None
        mask[y0:y1, x0:x1] = True
        return mask

    def segmentar(
        self,
        rgb: np.ndarray,
        *,
        largura_original: int,
        altura_original: int,
        escala_x: float,
        escala_y: float,
    ) -> ResultadoSegmentacao:
        self.chamadas += 1
        if self.erro is not None:
            raise self.erro
        altura, largura = rgb.shape[:2]
        deteccoes: list[DeteccaoSegmentada] = []
        for papel in self.papeis:
            mask = self._mascara_papel(papel, altura, largura)
            if mask is None or not np.any(mask):
                continue
            poligono, _ = extrair_poligono(
                mask,
                escala_x=escala_x,
                escala_y=escala_y,
                largura_original=largura_original,
                altura_original=altura_original,
                epsilon_rel=0.002,
                min_area_rel=0.00005,
                max_pontos=500,
            )
            if poligono is None:
                continue
            deteccoes.append(
                DeteccaoSegmentada(
                    classe=papel,
                    papel=papel,
                    score=self.score,
                    mascara=mask,
                    poligono=poligono,
                )
            )
        return ResultadoSegmentacao(
            deteccoes=deteccoes, avisos=[], dispositivo="cpu"
        )


class FakeEstimador:
    nome = "depth_pro"
    dispositivo = "cpu"

    def __init__(
        self,
        *,
        valor_m: float = 5.0,
        focal_px: float = 500.0,
        metrica: bool = True,
        erro: Exception | None = None,
        avisos: list[str] | None = None,
    ) -> None:
        self.valor_m = valor_m
        self.focal_px = focal_px
        self.metrica = metrica
        self.erro = erro
        self.avisos = avisos or []
        self.chamadas = 0
        self.ultima_focal: float | None = None

    def carregar(self) -> None:
        return None

    def info(self) -> dict[str, Any]:
        return {"modelo": self.nome, "dispositivo": "cpu"}

    def estimar(
        self, rgb: np.ndarray, focal_px: float | None
    ) -> ResultadoProfundidade:
        self.chamadas += 1
        self.ultima_focal = focal_px
        if self.erro is not None:
            raise self.erro
        depth = np.full(rgb.shape[:2], self.valor_m, dtype=np.float32)
        focal_saida = focal_px if focal_px is not None else self.focal_px
        return ResultadoProfundidade(
            profundidade_m=depth,
            focal_px=focal_saida,
            focal_estimada=focal_px is None,
            metrica=self.metrica,
            dispositivo="cpu",
            avisos=list(self.avisos),
        )
