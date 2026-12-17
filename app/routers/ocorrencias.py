"""Cadastro, consulta e gestão de ocorrências."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse

from app.deps import (
    UsuarioAtual,
    exigir_perfil,
    obter_servico_ocorrencias,
    obter_settings,
)
from app.erros import ErroArquivoMuitoGrande
from app.schemas import (
    AlterarStatus,
    OcorrenciaResposta,
    RespostaErro,
    StatusOcorrencia,
    UsuarioResposta,
)
from app.services.ocorrencias import ServicoOcorrencias

router = APIRouter(
    prefix="/v1/ocorrencias",
    tags=["ocorrencias"],
    responses={401: {"model": RespostaErro}, 404: {"model": RespostaErro}},
)

Servico = Annotated[ServicoOcorrencias, Depends(obter_servico_ocorrencias)]
# Fotos têm dados pessoais: nunca em cache compartilhado.
_CABECALHOS_IMAGEM = {
    "Cache-Control": "private, max-age=3600",
    "Vary": "Cookie",
    "X-Content-Type-Options": "nosniff",
}


@router.post("", response_model=OcorrenciaResposta, status_code=201)
def registrar(
    request: Request,
    usuario: Annotated[UsuarioResposta, Depends(exigir_perfil("USER", "ADMIN"))],
    servico: Servico,
    foto: Annotated[UploadFile, File(description="Foto JPEG ou PNG")],
    description: Annotated[str, Form()],
    latitude: Annotated[float, Form(ge=-90, le=90, allow_inf_nan=False)],
    longitude: Annotated[float, Form(ge=-180, le=180, allow_inf_nan=False)],
    location_accuracy: Annotated[float | None, Form(ge=0, allow_inf_nan=False)] = None,
    location_captured_at: Annotated[datetime | None, Form()] = None,
) -> OcorrenciaResposta:
    """Registra uma ocorrência e agenda a análise da foto."""
    max_bytes = obter_settings(request).max_upload_bytes
    dados = foto.file.read(max_bytes + 1)
    if len(dados) > max_bytes:
        raise ErroArquivoMuitoGrande(
            f"A foto excede o limite de {obter_settings(request).max_upload_mb:g} MB."
        )
    return servico.registrar(
        usuario,
        dados_foto=dados,
        content_type=foto.content_type,
        description=description,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
        location_captured_at=location_captured_at,
    )


@router.get("", response_model=list[OcorrenciaResposta])
def listar(
    usuario: UsuarioAtual,
    servico: Servico,
    status: StatusOcorrencia | None = None,
    antes_de: Annotated[int | None, Query(ge=1, description="Cursor de paginação")] = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[OcorrenciaResposta]:
    """Lista da mais nova para a mais antiga. USER recebe somente as próprias."""
    return servico.listar(usuario, status=status, antes_de=antes_de, limite=limite)


@router.get("/{ticket_id}", response_model=OcorrenciaResposta)
def detalhar(ticket_id: int, usuario: UsuarioAtual, servico: Servico) -> OcorrenciaResposta:
    return servico.detalhar(usuario, ticket_id)


@router.patch("/{ticket_id}", response_model=OcorrenciaResposta)
def alterar_status(
    ticket_id: int,
    dados: AlterarStatus,
    usuario: Annotated[UsuarioResposta, Depends(exigir_perfil("OPERATOR", "ADMIN"))],
    servico: Servico,
) -> OcorrenciaResposta:
    """Altera o status administrativo (independente do status da análise)."""
    return servico.alterar_status(usuario, ticket_id, dados.status)


@router.delete("/{ticket_id}", status_code=204)
def excluir(
    ticket_id: int,
    usuario: Annotated[UsuarioResposta, Depends(exigir_perfil("ADMIN"))],
    servico: Servico,
) -> None:
    """Exclui a ocorrência, a análise e as imagens."""
    servico.excluir(usuario, ticket_id)


@router.get("/{ticket_id}/foto", response_class=FileResponse)
def foto(
    ticket_id: int, usuario: UsuarioAtual, servico: Servico, miniatura: bool = False
) -> FileResponse:
    caminho = servico.arquivo_foto(usuario, ticket_id, miniatura=miniatura)
    return FileResponse(caminho, media_type="image/jpeg", headers=_CABECALHOS_IMAGEM)


@router.get("/{ticket_id}/profundidade", response_class=FileResponse)
def profundidade(
    ticket_id: int, usuario: UsuarioAtual, servico: Servico
) -> FileResponse:
    caminho = servico.arquivo_profundidade(usuario, ticket_id)
    return FileResponse(caminho, media_type="image/png", headers=_CABECALHOS_IMAGEM)
