"""Fábrica do estimador de profundidade selecionado na configuração."""

from __future__ import annotations

from app.config import Settings
from app.erros import ErroConfiguracao
from app.services.profundidade.base import (
    EstimadorProfundidade,
    ResultadoProfundidade,
)
from app.utils.device import InfoDispositivo

__all__ = [
    "EstimadorProfundidade",
    "ResultadoProfundidade",
    "criar_estimador",
]


def criar_estimador(
    settings: Settings, device: InfoDispositivo
) -> EstimadorProfundidade:
    if settings.depth_backend == "depth_pro":
        from app.services.profundidade.depth_pro import EstimadorDepthPro

        return EstimadorDepthPro(
            checkpoint=settings.depth_checkpoint,
            device=device,
            fp16=settings.depth_fp16,
            permitir_fallback_cpu=settings.depth_permitir_fallback_cpu,
        )
    raise ErroConfiguracao(
        f"DEPTH_BACKEND={settings.depth_backend!r} não implementado. "
        "Backends disponíveis: 'depth_pro'."
    )
