"""Interface comum dos estimadores de profundidade métrica."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class ResultadoProfundidade:
    profundidade_m: np.ndarray  # HxW float32, na resolução de trabalho
    focal_px: float | None  # focal correspondente à imagem de trabalho
    focal_estimada: bool
    metrica: bool
    dispositivo: str
    avisos: list[str] = field(default_factory=list)


class EstimadorProfundidade(ABC):
    """Contrato que qualquer estimador métrico deve cumprir."""

    nome: str

    @abstractmethod
    def carregar(self) -> None:
        """Carrega os pesos uma única vez."""

    @abstractmethod
    def estimar(
        self, rgb: np.ndarray, focal_px: float | None
    ) -> ResultadoProfundidade:
        """Retorna profundidade em metros na mesma resolução de ``rgb``."""

    @abstractmethod
    def info(self) -> dict[str, Any]:
        """Metadados para /health e logs, sem dados sensíveis."""
