from __future__ import annotations

import numpy as np
import pytest

from app.services.geometria import (
    combinar_incerteza,
    corrigir_profundidade_fio,
    distancia_minima_3d,
    interpolar_fixacoes,
    retroprojetar,
)
from app.services.segmentacao import extrair_poligono


def test_retroprojecao_pixels_conhecidos():
    mask = np.zeros((100, 200), dtype=bool)
    mask[50, 150] = True
    mask[60, 100] = True
    depth = np.full((100, 200), 2.0, dtype=np.float32)

    nuvem = retroprojetar(
        mask,
        depth,
        focal_px=100.0,
        max_pontos=100,
        z_min=0.1,
        z_max=100.0,
    )

    assert nuvem.pontos.shape == (2, 3)
    pontos = {tuple(np.round(p, 6)) for p in nuvem.pontos}
    assert (1.0, 0.0, 2.0) in pontos
    assert (0.0, 0.2, 2.0) in pontos
    assert nuvem.total_mascara == 2
    assert nuvem.descartados == 0


def test_distancias_e_3d_nao_apenas_2d():
    mask = np.zeros((100, 200), dtype=bool)
    mask[50, 100] = True  # mesma posição 2D nas duas nuvens
    depth_vegetacao = np.full((100, 200), 2.0, dtype=np.float32)
    depth_fio = np.full((100, 200), 3.0, dtype=np.float32)

    veg = retroprojetar(
        mask,
        depth_vegetacao,
        focal_px=100.0,
        max_pontos=10,
        z_min=0.1,
        z_max=100.0,
    )
    fio = retroprojetar(
        mask,
        depth_fio,
        focal_px=100.0,
        max_pontos=10,
        z_min=0.1,
        z_max=100.0,
    )
    resultado = distancia_minima_3d(
        veg.pontos,
        fio.pontos,
        percentil=2.0,
        percentil_janela=10.0,
    )
    assert resultado.distancia_m == pytest.approx(1.0)
    assert resultado.z_referencia_m == pytest.approx(2.5)


def test_percentil_baixo_e_robusto():
    x = np.arange(1, 101, dtype=np.float64)
    veg = np.column_stack((x, np.zeros_like(x), np.full_like(x, 5.0)))
    fio = np.array([[0.0, 0.0, 5.0]])

    resultado = distancia_minima_3d(
        veg,
        fio,
        percentil=2.0,
        percentil_janela=10.0,
    )
    assert resultado.distancia_m == pytest.approx(2.98)
    assert resultado.distancia_m > 1.0  # não é o mínimo absoluto
    assert resultado.dispersao_m > 0
    assert resultado.z_referencia_m == pytest.approx(5.0)
    assert resultado.n_distancias_janela == 10


def test_dispersao_zero_quando_distancias_iguais():
    veg = np.array([[1.0, 0.0, 5.0], [1.0, 0.0, 5.0], [1.0, 0.0, 5.0]])
    fio = np.array([[0.0, 0.0, 5.0]])
    resultado = distancia_minima_3d(
        veg,
        fio,
        percentil=2.0,
        percentil_janela=100.0,
    )
    assert resultado.dispersao_m == pytest.approx(0.0)


def test_distancias_vazias_falham():
    with pytest.raises(ValueError):
        distancia_minima_3d(
            np.empty((0, 3)),
            np.array([[0.0, 0.0, 1.0]]),
            percentil=2,
            percentil_janela=10,
        )


def test_retroprojecao_filtra_profundidade_invalida():
    mask = np.zeros((20, 20), dtype=bool)
    mask[0, 0] = mask[0, 1] = mask[0, 2] = mask[0, 3] = True
    depth = np.full((20, 20), 2.0, dtype=np.float32)
    depth[0, 0] = np.nan
    depth[0, 1] = 0
    depth[0, 2] = 500

    nuvem = retroprojetar(
        mask,
        depth,
        focal_px=10.0,
        max_pontos=10,
        z_min=0.1,
        z_max=100.0,
    )
    assert nuvem.total_mascara == 4
    assert nuvem.descartados == 3
    assert nuvem.pontos.shape == (1, 3)


def test_retroprojecao_sem_mascara_retorna_vazio():
    mask = np.zeros((10, 10), dtype=bool)
    depth = np.ones((10, 10), dtype=np.float32)
    nuvem = retroprojetar(
        mask, depth, focal_px=10.0, max_pontos=10, z_min=0.1, z_max=10
    )
    assert nuvem.pontos.shape == (0, 3)


def test_combinar_incerteza_em_quadratura():
    valor = combinar_incerteza(
        dispersao_m=3.0,
        z_referencia_m=10.0,
        erro_relativo_profundidade=0.4,
    )
    assert valor == pytest.approx(5.0)


def test_corrige_profundidade_fio_pela_mediana_da_vizinhanca():
    depth = np.full((80, 80), 7.0, dtype=np.float32)
    mask = np.zeros((80, 80), dtype=bool)
    mask[40, 20:60] = True
    depth[mask] = 999.0

    corrigida, avisos = corrigir_profundidade_fio(
        depth,
        mask,
        estrategia="mediana_vizinhanca",
        raio_px=5,
        z_min=0.1,
        z_max=50.0,
    )
    assert np.allclose(corrigida[mask], 7.0)
    assert "profundidade_fio_corrigida" in avisos


def test_corrigir_fio_sem_mascara_nao_altera():
    depth = np.ones((20, 20), dtype=np.float32)
    mask = np.zeros((20, 20), dtype=bool)
    corrigida, avisos = corrigir_profundidade_fio(
        depth,
        mask,
        estrategia="mediana_vizinhanca",
        raio_px=3,
        z_min=0.1,
        z_max=10.0,
    )
    assert corrigida is depth
    assert avisos == []


def test_estrategia_direta_nao_altera():
    depth = np.ones((20, 20), dtype=np.float32)
    mask = np.zeros((20, 20), dtype=bool)
    mask[5, 5] = True
    corrigida, avisos = corrigir_profundidade_fio(
        depth,
        mask,
        estrategia="direta",
        raio_px=3,
        z_min=0.1,
        z_max=10.0,
    )
    assert corrigida is depth
    assert avisos == []


def test_gancho_interpolacao_existe_e_falha_claramente():
    with pytest.raises(NotImplementedError, match="interpolar_fixacoes"):
        interpolar_fixacoes(
            np.ones((10, 10), dtype=np.float32),
            np.zeros((10, 10), dtype=bool),
            np.zeros((10, 10), dtype=bool),
        )


def test_extrair_poligono_escala_para_imagem_original():
    mask = np.zeros((100, 100), dtype=bool)
    mask[10:20, 20:40] = True
    poligono, descartados = extrair_poligono(
        mask,
        escala_x=2.0,
        escala_y=3.0,
        largura_original=200,
        altura_original=300,
        epsilon_rel=0.002,
        min_area_rel=0.00001,
        max_pontos=500,
    )
    assert descartados == 0
    assert poligono is not None
    xs = [p[0] for p in poligono]
    ys = [p[1] for p in poligono]
    assert min(xs) == pytest.approx(40, abs=2)
    assert max(xs) == pytest.approx(78, abs=2)
    assert min(ys) == pytest.approx(30, abs=3)
    assert max(ys) == pytest.approx(57, abs=3)
    assert all(0 <= x <= 199 for x in xs)
    assert all(0 <= y <= 299 for y in ys)


def test_extrair_poligono_ignora_area_minima():
    mask = np.zeros((100, 100), dtype=bool)
    mask[5, 5] = True
    poligono, _ = extrair_poligono(
        mask,
        escala_x=1.0,
        escala_y=1.0,
        largura_original=100,
        altura_original=100,
        epsilon_rel=0.002,
        min_area_rel=0.0001,
        max_pontos=500,
    )
    assert poligono is None
