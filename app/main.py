"""Ponto de entrada ASGI: uvicorn app.main:app."""

from __future__ import annotations

from app.fabrica import criar_app

# A configuração é lida no import. Se faltar variável obrigatória, o processo
# falha imediatamente com a mensagem do pydantic (fail-fast intencional).
app = criar_app()
