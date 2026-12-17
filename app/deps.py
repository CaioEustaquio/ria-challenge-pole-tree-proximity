"""Dependências HTTP: configuração, serviços e autenticação."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader

from app.config import Settings
from app.erros import ErroAutenticacao, ErroIndisponivel, ErroProibido
from app.schemas import PerfilAcesso, UsuarioResposta
from app.services.analise import ServicoAnalise
from app.services.ocorrencias import ServicoOcorrencias
from app.services.usuarios import ServicoUsuarios

COOKIE_SESSAO = "tree2wire_sessao"

cabeçalho_api_key = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Chave de API configurada em API_KEY.",
)


def obter_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:  # pragma: no cover - estado sempre criado pela fábrica
        raise ErroIndisponivel("Configuração não carregada.")
    return settings


def obter_servico(request: Request) -> ServicoAnalise:
    if not getattr(request.app.state, "prontos", False):
        raise ErroIndisponivel("Modelos ainda não carregados.")
    servico = getattr(request.app.state, "servico", None)
    if servico is None:  # ANALISE_HABILITADA=false
        raise ErroIndisponivel("Serviço de análise indisponível.")
    return servico


PerfilUsuario = Literal["padrao", "adm"]


@dataclass(frozen=True)
class ContextoAutenticacao:
    perfil: PerfilUsuario
    eh_adm: bool


def verificar_api_key(
    request: Request,
    x_api_key: Annotated[str | None, Security(cabeçalho_api_key)] = None,
) -> ContextoAutenticacao:
    settings = obter_settings(request)
    if not x_api_key:
        raise ErroAutenticacao()
    chave_admin = None
    if settings.api_key_admin is not None:
        chave_admin = (
            settings.api_key_admin.get_secret_value()
            if hasattr(settings.api_key_admin, "get_secret_value")
            else str(settings.api_key_admin)
        )
    if chave_admin and secrets.compare_digest(x_api_key, chave_admin):
        return ContextoAutenticacao(perfil="adm", eh_adm=True)
    esperada = settings.api_key.get_secret_value()
    if secrets.compare_digest(x_api_key, esperada):
        return ContextoAutenticacao(perfil="padrao", eh_adm=False)
    raise ErroAutenticacao()


# --- Sessão de usuário (interface web e ocorrências) --------------------------


def obter_servico_usuarios(request: Request) -> ServicoUsuarios:
    return request.app.state.servico_usuarios


def obter_servico_ocorrencias(request: Request) -> ServicoOcorrencias:
    return request.app.state.servico_ocorrencias


def obter_usuario_atual(
    request: Request,
    servico: Annotated[ServicoUsuarios, Depends(obter_servico_usuarios)],
) -> UsuarioResposta:
    token = request.cookies.get(COOKIE_SESSAO)
    usuario = servico.da_sessao(token) if token else None
    if usuario is None:
        raise ErroAutenticacao("Sessão ausente ou expirada. Entre novamente.")
    return usuario


UsuarioAtual = Annotated[UsuarioResposta, Depends(obter_usuario_atual)]


def exigir_perfil(*perfis: PerfilAcesso) -> Callable[..., UsuarioResposta]:
    def verificar(usuario: UsuarioAtual) -> UsuarioResposta:
        if usuario.role not in perfis:
            raise ErroProibido("Seu perfil não tem permissão para esta ação.")
        return usuario

    return verificar
