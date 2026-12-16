from __future__ import annotations

import pytest

from app.services.risco import (
    RISCO_ALTO,
    RISCO_BAIXO,
    RISCO_INDETERMINADO,
    RISCO_MEDIO,
    classificar_risco,
    validar_limiares,
)


def classificar(distancia: float | None, incerteza: float | None) -> str:
    return classificar_risco(
        distancia_min_m=distancia,
        incerteza_m=incerteza,
        limiar_alto_m=1.0,
        limiar_medio_m=2.0,
    ).risco


def test_limiares_exatos_pertencem_ao_risco_menor():
    assert classificar(1.0, 0.0) == RISCO_MEDIO
    assert classificar(2.0, 0.0) == RISCO_BAIXO


@pytest.mark.parametrize(
    ("distancia", "incerteza", "esperado"),
    [
        (0.5, 0.0, RISCO_ALTO),
        (0.999, 0.0, RISCO_ALTO),
        (1.001, 0.0, RISCO_MEDIO),
        (1.999, 0.0, RISCO_MEDIO),
        (2.001, 0.0, RISCO_BAIXO),
    ],
)
def test_faixas(distancia: float, incerteza: float, esperado: str):
    assert classificar(distancia, incerteza) == esperado


def test_usa_limite_inferior_da_incerteza():
    assert classificar(1.05, 0.10) == RISCO_ALTO
    assert classificar(2.05, 0.10) == RISCO_MEDIO
    assert classificar(2.20, 0.10) == RISCO_BAIXO


def test_distancia_zero_com_incerteza_nao_fica_negativa():
    resultado = classificar_risco(
        distancia_min_m=0.1,
        incerteza_m=5.0,
        limiar_alto_m=1.0,
        limiar_medio_m=2.0,
    )
    assert resultado.risco == RISCO_ALTO
    assert resultado.distancia_liquida_m == 0.0


@pytest.mark.parametrize(
    ("distancia", "incerteza", "motivo"),
    [
        (None, 0.2, "distancia_ausente"),
        (1.0, None, "distancia_ausente"),
        (float("nan"), 0.1, "distancia_invalida"),
        (-1.0, 0.1, "distancia_invalida"),
        (1.0, float("inf"), "incerteza_invalida"),
        (1.0, -0.1, "incerteza_invalida"),
    ],
)
def test_entradas_invalidas_viram_indeterminado(
    distancia: float | None, incerteza: float | None, motivo: str
):
    resultado = classificar_risco(
        distancia_min_m=distancia,
        incerteza_m=incerteza,
        limiar_alto_m=1.0,
        limiar_medio_m=2.0,
    )
    assert resultado.risco == RISCO_INDETERMINADO
    assert resultado.motivo == motivo


@pytest.mark.parametrize("alto,medio", [(0, 2), (2, 2), (3, 2), (-1, 2)])
def test_limiares_invalidos_falham(alto: float, medio: float):
    with pytest.raises(ValueError):
        validar_limiares(alto, medio)
