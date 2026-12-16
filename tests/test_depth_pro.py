"""Testes do adaptador Depth Pro sem carregar o checkpoint real."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from app.services.profundidade.depth_pro import EstimadorDepthPro  # noqa: E402
from app.utils.device import InfoDispositivo  # noqa: E402


class ModeloDepthProFalso:
    """Reproduz o contrato de ``DepthPro.infer`` que usamos."""

    def __init__(self, focal_estimada: float = 500.0) -> None:
        self.focal_estimada = focal_estimada
        self.ultima_focal: torch.Tensor | None = None

    def infer(self, x: torch.Tensor, f_px: torch.Tensor | None = None):
        # A implementação real chama f_px.squeeze(); float puro quebraria aqui.
        self.ultima_focal = f_px
        if f_px is None:
            f_px = torch.tensor(self.focal_estimada, dtype=x.dtype)
        altura, largura = x.shape[-2:]
        depth = torch.full(
            (altura, largura), 2.5, dtype=x.dtype, device=x.device
        )
        return {"depth": depth, "focallength_px": f_px.squeeze()}


def _estimador() -> EstimadorDepthPro:
    return EstimadorDepthPro(
        checkpoint=Path("checkpoint-inexistente.pt"),
        device=InfoDispositivo("cpu", "CPU", False),
        fp16=False,
        permitir_fallback_cpu=True,
    )


def test_focal_float_vira_tensor_antes_do_modelo():
    estimador = _estimador()
    modelo = ModeloDepthProFalso()
    estimador._model = modelo

    resultado = estimador.estimar(
        np.zeros((32, 48, 3), dtype=np.uint8), 123.0
    )

    assert isinstance(modelo.ultima_focal, torch.Tensor)
    assert float(modelo.ultima_focal) == pytest.approx(123.0)
    assert resultado.focal_px == pytest.approx(123.0)
    assert resultado.focal_estimada is False
    assert resultado.metrica is True
    assert resultado.profundidade_m.shape == (32, 48)
    assert np.allclose(resultado.profundidade_m, 2.5)


def test_focal_ausente_usa_estimativa_do_modelo():
    estimador = _estimador()
    estimador._model = ModeloDepthProFalso(focal_estimada=777.0)

    resultado = estimador.estimar(
        np.zeros((16, 16, 3), dtype=np.uint8), None
    )

    assert resultado.focal_px == pytest.approx(777.0)
    assert resultado.focal_estimada is True
