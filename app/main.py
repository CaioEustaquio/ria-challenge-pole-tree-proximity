"""Ponto de entrada ASGI: uvicorn app.main:app."""

from __future__ import annotations

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.fabrica import criar_app

# A configuração é lida no import. Se faltar variável obrigatória, o processo
# falha imediatamente com a mensagem do pydantic (fail-fast intencional).
app = criar_app()

_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
if _FRONTEND_DIR.is_dir():
    app.mount("/ui", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")

