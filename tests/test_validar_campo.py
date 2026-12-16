from __future__ import annotations

import math

import pytest

from scripts.validar_campo import calcular_metricas, percentil


def test_metricas_basicas():
    metricas = calcular_metricas([(2.0, 2.2), (1.0, 0.8), (3.0, 3.0)])
    assert metricas["n"] == 3
    assert metricas["erro_medio_m"] == pytest.approx(0.0)
    assert metricas["mae_m"] == pytest.approx(0.4 / 3)
    assert metricas["rmse_m"] == pytest.approx(math.sqrt((0.04 + 0.04) / 3))
    assert metricas["erro_max_abs_m"] == pytest.approx(0.2)
    assert metricas["p95_erro_abs_m"] == pytest.approx(0.2)


def test_metricas_vazias():
    metricas = calcular_metricas([])
    assert metricas["n"] == 0
    assert metricas["mae_m"] is None


def test_percentil_interpolado():
    assert percentil([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentil([1.0], 95) == 1.0
    assert percentil([], 95) is None
