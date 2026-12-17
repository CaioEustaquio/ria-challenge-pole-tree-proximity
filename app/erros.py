"""Erros de domínio e handlers HTTP com o corpo padronizado da API."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

LOGGER = logging.getLogger(__name__)


class ErroAPI(Exception):
    """Erro de domínio com status HTTP e código estável."""

    status_code = 500
    codigo = "erro_interno"

    def __init__(self, mensagem: str, *, codigo: str | None = None) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        if codigo:
            self.codigo = codigo


class ErroImagemInvalida(ErroAPI):
    status_code = 400
    codigo = "imagem_invalida"


class ErroAutenticacao(ErroAPI):
    status_code = 401
    codigo = "nao_autorizado"

    def __init__(self, mensagem: str = "X-API-Key ausente ou inválida.") -> None:
        super().__init__(mensagem)


class ErroProibido(ErroAPI):
    status_code = 403
    codigo = "proibido"


class ErroNaoEncontrado(ErroAPI):
    status_code = 404
    codigo = "nao_encontrado"


class ErroConflito(ErroAPI):
    status_code = 409
    codigo = "conflito"


class ErroArquivoMuitoGrande(ErroAPI):
    status_code = 413
    codigo = "arquivo_muito_grande"


class ErroParametros(ErroAPI):
    status_code = 422
    codigo = "parametros_invalidos"


class ErroIndisponivel(ErroAPI):
    status_code = 503
    codigo = "modelo_indisponivel"


class ErroInferencia(ErroAPI):
    status_code = 500
    codigo = "erro_inferencia"


class ErroConfiguracao(RuntimeError):
    """Falha de configuração detectada no startup (fail-fast)."""


def corpo_erro(codigo: str, mensagem: str) -> dict[str, str]:
    return {"erro": codigo, "mensagem": mensagem}


def _mensagem_validacao(exc: RequestValidationError) -> str:
    partes: list[str] = []
    for erro in exc.errors():
        local = ".".join(str(item) for item in erro.get("loc", []) if item != "body")
        msg = str(erro.get("msg", "valor inválido"))
        partes.append(f"{local}: {msg}" if local else msg)
    return "; ".join(partes) or "Parâmetros inválidos."


def instalar_handlers(app: FastAPI) -> None:
    @app.exception_handler(ErroAPI)
    async def tratar_erro_api(request: Request, exc: ErroAPI) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=corpo_erro(exc.codigo, exc.mensagem),
        )

    @app.exception_handler(RequestValidationError)
    async def tratar_validacao(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=corpo_erro("parametros_invalidos", _mensagem_validacao(exc)),
        )

    @app.exception_handler(StarletteHTTPException)
    async def tratar_http(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        mapa = {
            400: "requisicao_invalida",
            401: "nao_autorizado",
            403: "proibido",
            404: "nao_encontrado",
            405: "metodo_nao_permitido",
            413: "arquivo_muito_grande",
            415: "tipo_nao_suportado",
            422: "parametros_invalidos",
            503: "modelo_indisponivel",
        }
        codigo = mapa.get(exc.status_code, "erro_http")
        detalhe = exc.detail if isinstance(exc.detail, str) else codigo
        return JSONResponse(
            status_code=exc.status_code,
            content=corpo_erro(codigo, detalhe),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def tratar_inesperado(request: Request, exc: Exception) -> JSONResponse:
        LOGGER.exception(
            "erro inesperado",
            extra={"evento": "erro_inesperado", "caminho": request.url.path},
        )
        return JSONResponse(
            status_code=500,
            content=corpo_erro(
                "erro_interno", "Erro interno ao processar a requisição."
            ),
        )


def detalhes_excecao(exc: BaseException) -> dict[str, Any]:
    """Resumo seguro para log, sem stack trace no corpo da resposta."""
    return {"tipo": type(exc).__name__, "detalhe": str(exc)}
