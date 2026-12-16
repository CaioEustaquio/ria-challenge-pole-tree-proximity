"""Geometria 3D: retroprojeção, correção de profundidade de fios e distância."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.spatial import cKDTree


@dataclass
class NuvemPontos:
    """Pontos 3D no referencial da câmera e seus pixels correspondentes."""

    pontos: np.ndarray  # (N, 3) float64
    pixels: np.ndarray  # (N, 2) int64 (u, v)
    z: np.ndarray  # (N,) float64
    total_mascara: int
    descartados: int


@dataclass
class ResultadoDistancia:
    distancia_m: float
    dispersao_m: float
    z_referencia_m: float
    n_pontos_vegetacao: int
    n_pontos_fio: int
    n_distancias_janela: int
    avisos: list[str] = field(default_factory=list)


def retroprojetar(
    mascara: np.ndarray,
    profundidade: np.ndarray,
    *,
    focal_px: float,
    max_pontos: int,
    z_min: float,
    z_max: float,
) -> NuvemPontos:
    """Converte pixels da máscara em pontos 3D, com centro óptico no centro.

    Fórmulas do documento:
        X = (u - cx) * Z / fx
        Y = (v - cy) * Z / fy
        Z = profundidade
    """
    if mascara.ndim != 2 or profundidade.ndim != 2:
        raise ValueError("Máscara e profundidade precisam ser arrays 2D.")
    if mascara.shape != profundidade.shape:
        raise ValueError("Máscara e profundidade precisam ter a mesma resolução.")
    if not math.isfinite(focal_px) or focal_px <= 0:
        raise ValueError("Focal em pixels inválida.")

    altura, largura = mascara.shape
    vs, us = np.nonzero(mascara.astype(bool))
    total = int(vs.size)
    if total == 0:
        vazio = np.empty((0, 3), dtype=np.float64)
        return NuvemPontos(
            pontos=vazio,
            pixels=np.empty((0, 2), dtype=np.int64),
            z=np.empty((0,), dtype=np.float64),
            total_mascara=0,
            descartados=0,
        )

    z = np.asarray(profundidade[vs, us], dtype=np.float64)
    validos = np.isfinite(z) & (z >= z_min) & (z <= z_max)
    descartados = int((~validos).sum())
    vs = vs[validos]
    us = us[validos]
    z = z[validos]

    if z.size == 0:
        return NuvemPontos(
            pontos=np.empty((0, 3), dtype=np.float64),
            pixels=np.empty((0, 2), dtype=np.int64),
            z=np.empty((0,), dtype=np.float64),
            total_mascara=total,
            descartados=descartados,
        )

    if z.size > max_pontos:
        indices = np.linspace(0, z.size - 1, max_pontos, dtype=np.int64)
        vs = vs[indices]
        us = us[indices]
        z = z[indices]

    cx = largura / 2.0
    cy = altura / 2.0
    x = (us.astype(np.float64) - cx) * z / focal_px
    y = (vs.astype(np.float64) - cy) * z / focal_px
    pontos = np.column_stack((x, y, z))
    pixels = np.column_stack((us, vs)).astype(np.int64)
    return NuvemPontos(
        pontos=pontos,
        pixels=pixels,
        z=z,
        total_mascara=total,
        descartados=descartados,
    )


def distancia_minima_3d(
    pontos_vegetacao: np.ndarray,
    pontos_fio: np.ndarray,
    *,
    percentil: float,
    percentil_janela: float,
) -> ResultadoDistancia:
    """Consulta a menor distância 3D fio→vegetação usando um percentil baixo."""
    if pontos_vegetacao.ndim != 2 or pontos_vegetacao.shape[1] != 3:
        raise ValueError("Pontos de vegetação devem ter shape (N, 3).")
    if pontos_fio.ndim != 2 or pontos_fio.shape[1] != 3:
        raise ValueError("Pontos de fio devem ter shape (N, 3).")
    if pontos_vegetacao.shape[0] == 0 or pontos_fio.shape[0] == 0:
        raise ValueError("São necessários pontos de vegetação e de fio.")
    if not 0 <= percentil <= 100 or not 0 < percentil_janela <= 100:
        raise ValueError("Percentis inválidos.")

    arvore = cKDTree(pontos_fio)
    distancias, indices_fio = arvore.query(pontos_vegetacao, k=1, workers=-1)
    distancias = np.asarray(distancias, dtype=np.float64)
    indices_fio = np.asarray(indices_fio, dtype=np.int64)
    finitos = np.isfinite(distancias)
    if not np.any(finitos):
        raise ValueError("Nenhuma distância finita entre vegetação e fio.")
    distancias = distancias[finitos]
    indices_fio = indices_fio[finitos]
    z_vegetacao = np.asarray(pontos_vegetacao[finitos, 2], dtype=np.float64)
    z_fio = np.asarray(pontos_fio[indices_fio, 2], dtype=np.float64)

    distancia = float(np.percentile(distancias, percentil, method="linear"))

    limite_janela = float(
        np.percentile(distancias, percentil_janela, method="linear")
    )
    janela = distancias <= limite_janela
    n_janela = int(janela.sum())
    avisos: list[str] = []
    if n_janela >= 4:
        q25, q75 = np.percentile(distancias[janela], [25, 75])
        dispersao = float((q75 - q25) / 2.0)
    else:
        dispersao = 0.0
        avisos.append("poucos_pontos_para_dispersao")

    if n_janela > 0:
        z_ref = float(np.median(np.concatenate((z_vegetacao[janela], z_fio[janela]))))
    else:  # pragma: no cover - a janela sempre contém ao menos o próprio percentil
        z_ref = float(np.median(np.concatenate((z_vegetacao, z_fio))))

    return ResultadoDistancia(
        distancia_m=distancia,
        dispersao_m=max(0.0, dispersao),
        z_referencia_m=max(0.0, z_ref),
        n_pontos_vegetacao=int(pontos_vegetacao.shape[0]),
        n_pontos_fio=int(pontos_fio.shape[0]),
        n_distancias_janela=n_janela,
        avisos=avisos,
    )


def combinar_incerteza(
    *,
    dispersao_m: float,
    z_referencia_m: float,
    erro_relativo_profundidade: float,
) -> float:
    """Combina dispersão local e erro relativo do modelo em quadratura."""
    if not math.isfinite(dispersao_m) or dispersao_m < 0:
        dispersao_m = 0.0
    if not math.isfinite(z_referencia_m) or z_referencia_m < 0:
        z_referencia_m = 0.0
    if not math.isfinite(erro_relativo_profundidade) or erro_relativo_profundidade < 0:
        raise ValueError("Erro relativo de profundidade inválido.")
    erro_modelo = erro_relativo_profundidade * z_referencia_m
    return float(math.hypot(dispersao_m, erro_modelo))


def interpolar_fixacoes(
    profundidade: np.ndarray,
    mascara_fio: np.ndarray,
    mascara_postes: np.ndarray,
) -> np.ndarray:
    """Gancho para a estratégia futura: interpolar o fio entre os postes.

    A implementação fica deliberadamente isolada para não acoplar a
    heurística atual de vizinhança a uma futura modelagem estrutural.
    """
    raise NotImplementedError(
        "A estratégia 'interpolar_fixacoes' ainda não está implementada."
    )


def _mediana_anel(
    profundidade: np.ndarray,
    mask_anel: np.ndarray,
    *,
    z_min: float,
    z_max: float,
) -> float | None:
    valores = profundidade[mask_anel]
    valores = valores[np.isfinite(valores) & (valores >= z_min) & (valores <= z_max)]
    if valores.size == 0:
        return None
    return float(np.median(valores))


def corrigir_profundidade_fio(
    profundidade: np.ndarray,
    mascara_fio: np.ndarray,
    *,
    estrategia: str,
    raio_px: int,
    z_min: float,
    z_max: float,
) -> tuple[np.ndarray, list[str]]:
    """Substitui a profundidade de pixels de fio pela mediana da vizinhança.

    Estruturas finas são pouco confiáveis no mapa de profundidade. A correção
    é feita por componente conexo, usando um anel dilatado que exclui todos os
    pixels de fio. Componentes minúsculos (ruído) são ignorados.
    """
    if estrategia == "direta":
        return profundidade, []
    if estrategia != "mediana_vizinhanca":
        raise ValueError(f"Estratégia de profundidade de fio inválida: {estrategia!r}")
    if mascara_fio.ndim != 2 or profundidade.shape != mascara_fio.shape:
        raise ValueError("Máscara de fio e profundidade devem ter a mesma forma.")
    if raio_px < 1:
        raise ValueError("O raio da vizinhança deve ser >= 1.")

    mask = mascara_fio.astype(bool)
    if not np.any(mask):
        return profundidade, []

    n_componentes, rotulos = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    if n_componentes - 1 > 200:
        # Muitos fragmentos: uma única vizinhança global evita custo excessivo.
        kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * raio_px + 1, 2 * raio_px + 1)
        )
        anel = cv2.dilate(mask.astype(np.uint8), kernel, iterations=1).astype(bool)
        anel &= ~mask
        mediana = _mediana_anel(profundidade, anel, z_min=z_min, z_max=z_max)
        if mediana is None:
            return profundidade, ["fio_sem_profundidade_vizinhanca"]
        corrigida = profundidade.copy()
        corrigida[mask] = mediana
        return corrigida, [
            "profundidade_fio_corrigida",
            "muitos_componentes_fio",
        ]

    corrigida = profundidade.copy()
    corrigidos = 0
    avisos: list[str] = []
    altura, largura = mask.shape
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * raio_px + 1, 2 * raio_px + 1)
    )

    for rotulo in range(1, n_componentes):
        componente = rotulos == rotulo
        qtd = int(componente.sum())
        if qtd < 5:
            continue
        ys, xs = np.nonzero(componente)
        y0 = max(0, int(ys.min()) - raio_px)
        y1 = min(altura, int(ys.max()) + raio_px + 1)
        x0 = max(0, int(xs.min()) - raio_px)
        x1 = min(largura, int(xs.max()) + raio_px + 1)

        comp_crop = componente[y0:y1, x0:x1].astype(np.uint8)
        fio_crop = mask[y0:y1, x0:x1].astype(np.uint8)
        dil_crop = cv2.dilate(comp_crop, kernel, iterations=1).astype(bool)
        anel_crop = dil_crop & (fio_crop == 0)
        mediana = _mediana_anel(
            profundidade[y0:y1, x0:x1],
            anel_crop,
            z_min=z_min,
            z_max=z_max,
        )
        if mediana is None:
            # Sem anel válido, usa a própria vizinhança dilatada como fallback.
            mediana = _mediana_anel(
                profundidade[y0:y1, x0:x1],
                dil_crop,
                z_min=z_min,
                z_max=z_max,
            )
            if mediana is None:
                avisos.append("fio_sem_profundidade_vizinhanca")
                continue
            avisos.append("fio_sem_anel_valido")

        corrigida[y0:y1, x0:x1][componente[y0:y1, x0:x1]] = mediana
        corrigidos += 1

    if corrigidos:
        avisos.insert(0, "profundidade_fio_corrigida")
    return corrigida, list(dict.fromkeys(avisos))
