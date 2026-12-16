"""Classificação conservadora de risco a partir da distância e incerteza."""

from __future__ import annotations

import math
from dataclasses import dataclass

RISCO_BAIXO = "baixo"
RISCO_MEDIO = "medio"
RISCO_ALTO = "alto"
RISCO_INDETERMINADO = "indeterminado"


@dataclass(frozen=True)
class ResultadoRisco:
    risco: str
    distancia_liquida_m: float | None
    motivo: str | None = None


def validar_limiares(limiar_alto_m: float, limiar_medio_m: float) -> None:
    if not (
        math.isfinite(limiar_alto_m)
        and math.isfinite(limiar_medio_m)
        and 0 < limiar_alto_m < limiar_medio_m
    ):
        raise ValueError(
            "Limiares inválidos: exige-se 0 < limiar_alto < limiar_medio."
        )


def classificar_risco(
    *,
    distancia_min_m: float | None,
    incerteza_m: float | None,
    limiar_alto_m: float,
    limiar_medio_m: float,
) -> ResultadoRisco:
    """Classifica usando o limite inferior da faixa (abordagem conservadora).

    - alto:    distancia - incerteza < limiar_alto
    - medio:   distancia - incerteza < limiar_medio
    - baixo:   caso contrário

    A comparação é estrita: exatamente no limiar, o risco é o menor.
    """
    validar_limiares(limiar_alto_m, limiar_medio_m)
    if distancia_min_m is None or incerteza_m is None:
        return ResultadoRisco(
            risco=RISCO_INDETERMINADO,
            distancia_liquida_m=None,
            motivo="distancia_ausente",
        )
    if not math.isfinite(distancia_min_m) or distancia_min_m < 0:
        return ResultadoRisco(
            risco=RISCO_INDETERMINADO,
            distancia_liquida_m=None,
            motivo="distancia_invalida",
        )
    if not math.isfinite(incerteza_m) or incerteza_m < 0:
        return ResultadoRisco(
            risco=RISCO_INDETERMINADO,
            distancia_liquida_m=None,
            motivo="incerteza_invalida",
        )

    liquida = max(0.0, distancia_min_m - incerteza_m)
    if liquida < limiar_alto_m:
        risco = RISCO_ALTO
    elif liquida < limiar_medio_m:
        risco = RISCO_MEDIO
    else:
        risco = RISCO_BAIXO
    return ResultadoRisco(risco=risco, distancia_liquida_m=liquida)
