"""Gestão de usuários (somente ADMIN)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import exigir_perfil, obter_servico_usuarios
from app.schemas import NovoUsuario, RespostaErro, UsuarioResposta
from app.services.usuarios import ServicoUsuarios

router = APIRouter(
    prefix="/v1/usuarios",
    tags=["usuarios"],
    dependencies=[Depends(exigir_perfil("ADMIN"))],
    responses={401: {"model": RespostaErro}, 403: {"model": RespostaErro}},
)

Servico = Annotated[ServicoUsuarios, Depends(obter_servico_usuarios)]


@router.get("", response_model=list[UsuarioResposta], summary="Lista os usuários")
def listar(servico: Servico) -> list[UsuarioResposta]:
    return servico.listar()


@router.post(
    "",
    response_model=UsuarioResposta,
    status_code=201,
    responses={409: {"model": RespostaErro}},
    summary="Cadastra um usuário",
)
def criar(dados: NovoUsuario, servico: Servico) -> UsuarioResposta:
    return servico.criar(**dados.model_dump())
