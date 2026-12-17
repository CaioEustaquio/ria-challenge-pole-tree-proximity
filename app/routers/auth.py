"""Login, logout e usuário da sessão."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.deps import COOKIE_SESSAO, UsuarioAtual, obter_servico_usuarios, obter_settings
from app.schemas import CredenciaisLogin, RespostaErro, UsuarioResposta
from app.services.usuarios import ServicoUsuarios

router = APIRouter(
    prefix="/v1/auth", tags=["autenticacao"], responses={401: {"model": RespostaErro}}
)

Servico = Annotated[ServicoUsuarios, Depends(obter_servico_usuarios)]


@router.post("/login", response_model=UsuarioResposta, summary="Inicia uma sessão")
def entrar(
    credenciais: CredenciaisLogin, request: Request, response: Response, servico: Servico
) -> UsuarioResposta:
    settings = obter_settings(request)
    sessao = servico.entrar(credenciais.username, credenciais.password)
    response.set_cookie(
        COOKIE_SESSAO,
        sessao.token,
        max_age=int(settings.sessao_horas * 3600),
        httponly=True,
        secure=settings.cookie_seguro,
        samesite="lax",
    )
    return sessao.usuario


@router.post("/logout", status_code=204, summary="Encerra a sessão atual")
def sair(request: Request, response: Response, servico: Servico) -> None:
    token = request.cookies.get(COOKIE_SESSAO)
    if token:
        servico.sair(token)
    response.delete_cookie(COOKIE_SESSAO)


@router.get("/eu", response_model=UsuarioResposta, summary="Usuário autenticado")
def eu(usuario: UsuarioAtual) -> UsuarioResposta:
    return usuario
