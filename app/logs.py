"""Logs estruturados em JSON, sem dados sensíveis."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

_CAMPOS_EXTRA = (
    "id_analise",
    "evento",
    "dispositivo",
    "modelo_profundidade",
    "risco",
    "distancia_min_m",
    "incerteza_m",
    "confianca",
    "tempo_ms",
    "status",
    "caminho",
    "detalhe",
)


class FormatadorJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": record.getMessage(),
        }
        for campo in _CAMPOS_EXTRA:
            valor = getattr(record, campo, None)
            if valor is not None:
                base[campo] = valor
        if record.exc_info:
            base["excecao"] = self.formatException(record.exc_info)
        return json.dumps(base, ensure_ascii=False, default=str)


def configurar_logs(*, nivel: str = "INFO", json_: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    if json_:
        handler.setFormatter(FormatadorJSON())
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s"
            )
        )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, nivel.upper(), logging.INFO))

    # Evita que bibliotecas de terceiros imprimam credenciais/URLs ruidosas.
    for nome in ("httpx", "urllib3", "PIL", "matplotlib"):
        logging.getLogger(nome).setLevel(logging.WARNING)
