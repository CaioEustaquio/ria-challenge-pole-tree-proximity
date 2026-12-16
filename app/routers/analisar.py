"""Endpoint POST /v1/analisar."""

from __future__ import annotations

import logging
import math
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.deps import (
    ContextoAutenticacao,
    obter_servico,
    obter_settings,
    verificar_api_key,
)
from app.erros import (
    ErroArquivoMuitoGrande,
    ErroImagemInvalida,
    ErroParametros,
)
from app.schemas import RespostaAnalise, RespostaErro, RespostaPerfil

LOGGER = logging.getLogger(__name__)

router = APIRouter(
    prefix="/v1",
    tags=["analise"],
    dependencies=[Depends(verificar_api_key)],
)

TAMANHO_BLOCO = 1024 * 1024


async def _ler_upload_limitado(arquivo: UploadFile, max_bytes: int) -> bytes:
    if arquivo.size is not None and arquivo.size > max_bytes:
        raise ErroArquivoMuitoGrande(
            f"Arquivo excede o limite configurado de {max_bytes} bytes."
        )
    pedacos: list[bytes] = []
    total = 0
    while True:
        pedaco = await arquivo.read(TAMANHO_BLOCO)
        if not pedaco:
            break
        total += len(pedaco)
        if total > max_bytes:
            raise ErroArquivoMuitoGrande(
                f"Arquivo excede o limite configurado de {max_bytes} bytes."
            )
        pedacos.append(pedaco)
    if not pedacos:
        raise ErroImagemInvalida("Arquivo vazio.")
    return b"".join(pedacos)


def _validar_coordenadas(
    latitude: float | None, longitude: float | None
) -> None:
    if latitude is not None:
        if not math.isfinite(latitude) or not -90 <= latitude <= 90:
            raise ErroParametros("latitude deve estar entre -90 e 90.")
    if longitude is not None:
        if not math.isfinite(longitude) or not -180 <= longitude <= 180:
            raise ErroParametros("longitude deve estar entre -180 e 180.")


def _validar_focal(focal_length_px: float | None) -> None:
    if focal_length_px is None:
        return
    if not math.isfinite(focal_length_px) or not (0 < focal_length_px <= 1e7):
        raise ErroParametros(
            "focal_length_px deve ser um número finito entre 0 e 1e7."
        )


def _sanitizar_device_model(device_model: str | None) -> str | None:
    if device_model is None:
        return None
    limpo = re.sub(r"[\x00-\x1f\x7f]", "", device_model).strip()
    if len(limpo) > 100:
        raise ErroParametros("device_model deve ter no máximo 100 caracteres.")
    return limpo or None


@router.get(
    "/perfil",
    response_model=RespostaPerfil,
    responses={401: {"model": RespostaErro}},
    summary="Retorna o perfil associado à X-API-Key informada",
)
async def obter_perfil(
    auth: Annotated[ContextoAutenticacao, Depends(verificar_api_key)],
) -> RespostaPerfil:
    return RespostaPerfil(perfil=auth.perfil, eh_adm=auth.eh_adm)


@router.post(
    "/analisar",
    response_model=RespostaAnalise,
    responses={
        400: {"model": RespostaErro},
        401: {"model": RespostaErro},
        413: {"model": RespostaErro},
        422: {"model": RespostaErro},
        503: {"model": RespostaErro},
    },
    summary="Analisa uma foto e estima o risco de conflito",
)
async def analisar(
    request: Request,
    auth: Annotated[ContextoAutenticacao, Depends(verificar_api_key)],
    file: Annotated[UploadFile, File(description="Foto JPEG ou PNG")],
    latitude: Annotated[float | None, Form()] = None,
    longitude: Annotated[float | None, Form()] = None,
    focal_length_px: Annotated[float | None, Form()] = None,
    device_model: Annotated[str | None, Form()] = None,
) -> RespostaAnalise:
    settings = obter_settings(request)
    servico = obter_servico(request)
    id_analise = str(uuid.uuid4())
    request.state.id_analise = id_analise

    max_bytes = settings.max_upload_bytes
    declarado = request.headers.get("content-length")
    if declarado:
        try:
            if int(declarado) > max_bytes + TAMANHO_BLOCO:
                raise ErroArquivoMuitoGrande(
                    f"Arquivo excede o limite configurado de {max_bytes} bytes."
                )
        except ValueError:
            pass

    _validar_coordenadas(latitude, longitude)
    _validar_focal(focal_length_px)
    device_model_limpo = _sanitizar_device_model(device_model)

    try:
        dados = await _ler_upload_limitado(file, max_bytes)
    finally:
        await file.close()

    resposta = await run_in_threadpool(
        servico.processar,
        dados=dados,
        content_type=file.content_type,
        focal_length_px=focal_length_px,
        device_model=device_model_limpo,
        id_analise=id_analise,
        incluir_mapa_profundidade=auth.eh_adm,
    )

    LOGGER.info(
        "análise concluída",
        extra={
            "id_analise": id_analise,
            "evento": "analise_concluida",
            "status": "ok",
            "risco": resposta.risco,
            "distancia_min_m": resposta.distancia_min_m,
            "incerteza_m": resposta.incerteza_m,
            "confianca": resposta.confianca,
            "dispositivo": resposta.dispositivo,
            "modelo_profundidade": resposta.modelo_profundidade,
            "tempo_ms": resposta.tempo_ms.model_dump(),
        },
    )
    return resposta
