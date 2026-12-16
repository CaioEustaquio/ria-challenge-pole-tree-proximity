"""Endpoint de saúde."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.deps import obter_settings
from app.erros import ErroIndisponivel
from app.schemas import RespostaHealth

router = APIRouter(tags=["infra"])


@router.get("/health", response_model=RespostaHealth)
def health(request: Request) -> RespostaHealth:
    if not getattr(request.app.state, "prontos", False):
        raise ErroIndisponivel("Modelos ainda não carregados.")
    settings = obter_settings(request)
    return RespostaHealth(
        status="ok",
        device=str(getattr(request.app.state, "device", "desconhecido")),
        depth_model=settings.depth_backend,
    )
