"""Wrapper do YOLO11-seg e extração de polígonos em coordenadas originais."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from app.erros import ErroConfiguracao
from app.utils.device import InfoDispositivo

LOGGER = logging.getLogger(__name__)


@dataclass
class DeteccaoSegmentada:
    classe: str
    papel: str
    score: float
    mascara: np.ndarray  # bool, resolução de trabalho
    poligono: list[list[float]]  # pixels da imagem original
    componentes_descartados: int = 0


@dataclass
class ResultadoSegmentacao:
    deteccoes: list[DeteccaoSegmentada]
    avisos: list[str] = field(default_factory=list)
    dispositivo: str = ""


def _normalizar_names(names: object) -> dict[int, str]:
    if isinstance(names, dict):
        return {int(chave): str(valor) for chave, valor in names.items()}
    if isinstance(names, (list, tuple)):
        return {indice: str(valor) for indice, valor in enumerate(names)}
    raise ErroConfiguracao("Não foi possível ler model.names do YOLO.")


def extrair_poligono(
    mascara: np.ndarray,
    *,
    escala_x: float,
    escala_y: float,
    largura_original: int,
    altura_original: int,
    epsilon_rel: float,
    min_area_rel: float,
    max_pontos: int,
) -> tuple[list[list[float]] | None, int]:
    """Extrai o maior contorno externo e simplifica em pixels originais."""
    mask = mascara.astype(np.uint8)
    contornos, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contornos:
        return None, 0

    area_minima = max(1.0, min_area_rel * mascara.size)
    relevantes = [c for c in contornos if cv2.contourArea(c) >= area_minima]
    descartados = max(0, len(contornos) - len(relevantes))
    if not relevantes:
        return None, descartados

    contorno = max(relevantes, key=cv2.contourArea)
    descartados += max(0, len(relevantes) - 1)
    perimetro = float(cv2.arcLength(contorno, True))
    epsilon = max(1.0, epsilon_rel * perimetro)
    aproximado = cv2.approxPolyDP(contorno, epsilon, True)

    tentativas = 0
    while len(aproximado) > max_pontos and tentativas < 20:
        epsilon *= 1.5
        aproximado = cv2.approxPolyDP(contorno, epsilon, True)
        tentativas += 1

    pontos: list[list[float]] = []
    for ponto in aproximado.reshape(-1, 2):
        x = float(ponto[0]) * escala_x
        y = float(ponto[1]) * escala_y
        x = min(max(x, 0.0), float(largura_original - 1))
        y = min(max(y, 0.0), float(altura_original - 1))
        pontos.append([round(x, 1), round(y, 1)])

    if len(pontos) >= 2 and pontos[0] == pontos[-1]:
        pontos.pop()
    if len(pontos) < 3:
        return None, descartados
    return pontos, descartados


class SegmentadorYOLO:
    """Carrega o modelo uma vez e segmenta imagens RGB de trabalho."""

    def __init__(
        self,
        *,
        pesos: Path,
        classes: dict[str, str],
        conf: float,
        imgsz: int,
        device: InfoDispositivo,
        epsilon_rel: float,
        min_area_rel: float,
        max_pontos_poligono: int,
        max_deteccoes_por_papel: int,
    ) -> None:
        self._pesos = Path(pesos)
        self._classes = dict(classes)
        self._conf = conf
        self._imgsz = imgsz
        self._device = device
        self._epsilon_rel = epsilon_rel
        self._min_area_rel = min_area_rel
        self._max_pontos_poligono = max_pontos_poligono
        self._max_deteccoes_por_papel = max_deteccoes_por_papel
        self._model = None
        self._names: dict[int, str] = {}

    @property
    def dispositivo(self) -> str:
        return self._device.tipo

    def carregar(self) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as exc:  # pragma: no cover - depende do ambiente
            raise ErroConfiguracao(
                "Ultralytics não está instalado; rode 'uv sync' na raiz do projeto."
            ) from exc

        self._model = YOLO(str(self._pesos), task="segment")
        self._names = _normalizar_names(self._model.names)

        nomes_conhecidos = set(self._names.values())
        faltantes = sorted(set(self._classes) - nomes_conhecidos)
        if faltantes:
            raise ErroConfiguracao(
                "YOLO_CLASSES referencia classes que não existem nos pesos: "
                f"{faltantes}. Classes disponíveis: {sorted(nomes_conhecidos)}."
            )
        papeis = set(self._classes.values())
        for papel in ("vegetacao", "fio"):
            if papel not in papeis:
                raise ErroConfiguracao(
                    f"YOLO_CLASSES não mapeia nenhuma classe para o papel {papel!r}."
                )
        nao_mapeadas = sorted(nomes_conhecidos - set(self._classes))
        if nao_mapeadas:
            LOGGER.warning(
                "classes do YOLO ignoradas por não estarem em YOLO_CLASSES: %s",
                nao_mapeadas,
                extra={"evento": "classes_yolo_ignoradas"},
            )
        LOGGER.info(
            "modelo de segmentação carregado",
            extra={
                "evento": "yolo_carregado",
                "dispositivo": self._device.tipo,
                "detalhe": {"classes": sorted(nomes_conhecidos)},
            },
        )

    def segmentar(
        self,
        rgb: np.ndarray,
        *,
        largura_original: int,
        altura_original: int,
        escala_x: float,
        escala_y: float,
    ) -> ResultadoSegmentacao:
        if self._model is None:
            raise RuntimeError("Segmentador não carregado.")
        if rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("Imagem de entrada deve ser RGB HxWx3.")

        # Ultralytics espera BGR quando recebe um array numpy.
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        previsoes = self._model.predict(
            source=bgr,
            imgsz=self._imgsz,
            conf=self._conf,
            device=self._device.tipo,
            quantize=16 if self._device.fp16_disponivel else 32,
            retina_masks=True,
            verbose=False,
            max_det=max(100, self._max_deteccoes_por_papel * 3),
        )
        if not previsoes:
            return ResultadoSegmentacao([], [], self._device.tipo)

        previsao = previsoes[0]
        if previsao.masks is None or previsao.boxes is None or len(previsao.boxes) == 0:
            return ResultadoSegmentacao([], [], self._device.tipo)

        masks = previsao.masks.data
        masks_np = masks.detach().cpu().numpy()
        classes = previsao.boxes.cls.detach().cpu().numpy().astype(int)
        scores = previsao.boxes.conf.detach().cpu().numpy().astype(float)

        altura, largura = rgb.shape[:2]
        deteccoes: list[DeteccaoSegmentada] = []
        avisos: list[str] = []

        for mascara_bruta, indice_classe, score in zip(
            masks_np, classes, scores, strict=True
        ):
            classe = self._names.get(int(indice_classe), str(indice_classe))
            papel = self._classes.get(classe)
            if papel is None:
                aviso = f"classe_nao_mapeada:{classe}"
                if aviso not in avisos:
                    avisos.append(aviso)
                continue

            mascara = mascara_bruta > 0.5
            if mascara.shape != (altura, largura):
                mascara = cv2.resize(
                    mascara.astype(np.uint8),
                    (largura, altura),
                    interpolation=cv2.INTER_NEAREST,
                ).astype(bool)
            if not np.any(mascara):
                continue

            poligono, descartados = extrair_poligono(
                mascara,
                escala_x=escala_x,
                escala_y=escala_y,
                largura_original=largura_original,
                altura_original=altura_original,
                epsilon_rel=self._epsilon_rel,
                min_area_rel=self._min_area_rel,
                max_pontos=self._max_pontos_poligono,
            )
            if poligono is None:
                if "poligono_muito_pequeno" not in avisos:
                    avisos.append("poligono_muito_pequeno")
                continue
            if descartados:
                if "poligono_fragmentado" not in avisos:
                    avisos.append("poligono_fragmentado")
            deteccoes.append(
                DeteccaoSegmentada(
                    classe=classe,
                    papel=papel,
                    score=float(min(max(score, 0.0), 1.0)),
                    mascara=mascara,
                    poligono=poligono,
                    componentes_descartados=descartados,
                )
            )

        # Limita por papel, mantendo as detecções de maior score.
        limitadas: list[DeteccaoSegmentada] = []
        for papel in ("vegetacao", "fio", "poste"):
            grupo = [d for d in deteccoes if d.papel == papel]
            grupo.sort(key=lambda d: d.score, reverse=True)
            if len(grupo) > self._max_deteccoes_por_papel:
                if "deteccoes_truncadas" not in avisos:
                    avisos.append("deteccoes_truncadas")
                grupo = grupo[: self._max_deteccoes_por_papel]
            limitadas.extend(grupo)

        return ResultadoSegmentacao(
            deteccoes=limitadas,
            avisos=avisos,
            dispositivo=self._device.tipo,
        )
