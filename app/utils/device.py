"""Seleção automática/forçada do dispositivo de inferência."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.erros import ErroConfiguracao

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class InfoDispositivo:
    tipo: str
    descricao: str
    fp16_disponivel: bool


def selecionar_dispositivo(preferencia: str = "auto") -> InfoDispositivo:
    """Seleciona cuda > mps > cpu, salvo se o dispositivo for forçado."""
    try:
        import torch
    except ImportError as exc:  # pragma: no cover - depende do ambiente
        raise ErroConfiguracao(
            "PyTorch não está instalado. Rode 'uv sync' na raiz do projeto."
        ) from exc

    preferencia = (preferencia or "auto").lower()
    if preferencia not in {"auto", "cuda", "mps", "cpu"}:
        raise ErroConfiguracao(
            f"DEVICE={preferencia!r} inválido. Use auto, cuda, mps ou cpu."
        )

    if preferencia in {"auto", "cuda"} and torch.cuda.is_available():
        indice = 0
        nome = torch.cuda.get_device_name(indice)
        return InfoDispositivo(
            tipo=f"cuda:{indice}",
            descricao=nome,
            fp16_disponivel=True,
        )

    if preferencia in {"auto", "mps"} and getattr(
        torch.backends, "mps", None
    ) is not None and torch.backends.mps.is_available():
        return InfoDispositivo(
            tipo="mps",
            descricao="Apple Silicon GPU (MPS)",
            fp16_disponivel=False,
        )

    if preferencia in {"auto", "cpu"}:
        return InfoDispositivo(
            tipo="cpu",
            descricao="CPU",
            fp16_disponivel=False,
        )

    raise ErroConfiguracao(
        f"DEVICE={preferencia!r} foi forçado, mas não está disponível nesta máquina."
    )


def sincronizar(info: InfoDispositivo) -> None:
    """Sincroniza a GPU para que os tempos medidos sejam reais."""
    if info.tipo.startswith("cuda"):
        import torch

        torch.cuda.synchronize()
    elif info.tipo == "mps":
        import torch

        if hasattr(torch, "mps") and hasattr(torch.mps, "synchronize"):
            torch.mps.synchronize()
