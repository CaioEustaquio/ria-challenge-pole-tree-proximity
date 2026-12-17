"""Fábrica da aplicação FastAPI, com injeção de serviços para testes."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.banco import Banco
from app.config import Settings
from app.erros import ErroConfiguracao, instalar_handlers
from app.logs import configurar_logs
from app.routers import analisar, auth, health, ocorrencias, usuarios
from app.services.analise import ServicoAnalise
from app.services.armazenamento import ArmazenamentoImagens
from app.services.ocorrencias import ServicoOcorrencias
from app.services.processador import ProcessadorAnalises
from app.services.profundidade import criar_estimador
from app.services.profundidade.base import EstimadorProfundidade
from app.services.segmentacao import SegmentadorYOLO
from app.services.usuarios import ServicoUsuarios
from app.utils.device import InfoDispositivo, selecionar_dispositivo

LOGGER = logging.getLogger(__name__)

DIR_FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


class _ArquivosInterface(StaticFiles):
    """Obriga o navegador a revalidar, para não misturar versões após um deploy."""

    def file_response(self, *args, **kwargs) -> Response:
        resposta = super().file_response(*args, **kwargs)
        resposta.headers["Cache-Control"] = "no-cache"
        return resposta


def _validar_arquivos(
    settings: Settings,
    *,
    criar_segmentador: bool,
    criar_profundidade: bool,
) -> None:
    problemas: list[str] = []
    if criar_segmentador and not settings.yolo_pesos.is_file():
        problemas.append(f"YOLO_PESOS não encontrado: {settings.yolo_pesos}")
    if criar_profundidade and not settings.depth_checkpoint.is_file():
        problemas.append(
            f"DEPTH_CHECKPOINT não encontrado: {settings.depth_checkpoint}"
        )
    if settings.salvar_imagens:
        try:
            settings.dir_imagens.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            problemas.append(
                f"não foi possível criar DIR_IMAGENS={settings.dir_imagens}: {exc}"
            )
    if problemas:
        raise ErroConfiguracao(
            "Configuração inválida:\n- " + "\n- ".join(problemas)
        )


def criar_app(
    settings: Settings | None = None,
    *,
    segmentador: SegmentadorYOLO | None = None,
    estimador: EstimadorProfundidade | None = None,
    device: InfoDispositivo | None = None,
) -> FastAPI:
    settings = settings or Settings()
    configurar_logs(nivel=settings.log_level, json_=settings.log_json)

    dispositivo_injetado = device
    segmentador_injetado = segmentador
    estimador_injetado = estimador

    async def carregar_modelos(app: FastAPI) -> None:
        _validar_arquivos(
            settings,
            criar_segmentador=segmentador_injetado is None,
            criar_profundidade=estimador_injetado is None,
        )

        if dispositivo_injetado is not None:
            dispositivo = dispositivo_injetado
        elif segmentador_injetado is not None and estimador_injetado is not None:
            # Serviços falsos em testes não exigem torch.
            dispositivo = InfoDispositivo(
                tipo="cpu", descricao="serviços injetados", fp16_disponivel=False
            )
        else:
            dispositivo = await run_in_threadpool(
                selecionar_dispositivo, settings.device
            )

        seg = segmentador_injetado or SegmentadorYOLO(
            pesos=settings.yolo_pesos,
            classes=settings.yolo_classes,
            conf=settings.yolo_conf,
            imgsz=settings.yolo_imgsz,
            device=dispositivo,
            epsilon_rel=settings.simplificar_epsilon_rel,
            min_area_rel=settings.min_area_poligono_rel,
            max_pontos_poligono=settings.max_pontos_poligono,
            max_deteccoes_por_papel=settings.max_deteccoes_por_papel,
        )
        est = estimador_injetado or criar_estimador(settings, dispositivo)

        LOGGER.info(
            "carregando modelos no startup",
            extra={
                "evento": "startup",
                "dispositivo": dispositivo.tipo,
                "modelo_profundidade": settings.depth_backend,
                "detalhe": {
                    "device_forcado": settings.device,
                    "descricao_device": dispositivo.descricao,
                },
            },
        )
        try:
            await run_in_threadpool(seg.carregar)
        except Exception as exc:
            raise ErroConfiguracao(
                "Falha ao carregar o modelo de segmentação: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        try:
            await run_in_threadpool(est.carregar)
        except Exception as exc:
            if isinstance(exc, ErroConfiguracao):
                raise
            raise ErroConfiguracao(
                "Falha ao carregar o modelo de profundidade: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

        dispositivo_final = InfoDispositivo(
            tipo=getattr(est, "dispositivo", dispositivo.tipo),
            descricao=dispositivo.descricao,
            fp16_disponivel=dispositivo.fp16_disponivel,
        )
        app.state.segmentador = seg
        app.state.estimador = est
        app.state.device = dispositivo_final.tipo
        app.state.info_device = dispositivo_final
        app.state.servico = ServicoAnalise(
            settings=settings,
            segmentador=seg,
            estimador=est,
            device=dispositivo_final,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.prontos = False
        app.state.servico = None
        app.state.segmentador = None
        app.state.estimador = None
        processador: ProcessadorAnalises | None = None

        try:
            banco = Banco(settings.caminho_banco)
            armazenamento = ArmazenamentoImagens(settings.uploads_dir)
            try:
                await run_in_threadpool(banco.migrar)
                armazenamento.preparar()
            except (sqlite3.Error, OSError) as exc:
                raise ErroConfiguracao(
                    "Falha ao preparar DATABASE_URL/UPLOADS_DIR: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc

            if settings.analise_habilitada:
                await carregar_modelos(app)
                processador = ProcessadorAnalises(
                    banco=banco,
                    armazenamento=armazenamento,
                    servico=app.state.servico,
                )
                await run_in_threadpool(processador.iniciar)
            else:
                app.state.device = "desativado"
                LOGGER.warning(
                    "análise desabilitada: ocorrências ficarão com status PENDING",
                    extra={"evento": "analise_desabilitada"},
                )

            app.state.servico_usuarios = ServicoUsuarios(
                banco, sessao_horas=settings.sessao_horas
            )
            app.state.servico_ocorrencias = ServicoOcorrencias(
                banco=banco,
                armazenamento=armazenamento,
                settings=settings,
                processador=processador,
            )
            app.state.prontos = True
            LOGGER.info(
                "startup concluído",
                extra={
                    "evento": "startup_concluido",
                    "dispositivo": app.state.device,
                    "modelo_profundidade": settings.depth_backend,
                },
            )
        except Exception:
            LOGGER.exception(
                "falha no startup; a aplicação não aceitará requisições",
                extra={"evento": "startup_falhou"},
            )
            raise

        try:
            yield
        finally:
            app.state.prontos = False
            app.state.servico = None
            if processador is not None:
                await run_in_threadpool(processador.encerrar)
            LOGGER.info("shutdown concluído", extra={"evento": "shutdown"})

    app = FastAPI(
        title="API de conflito vegetação × rede elétrica",
        description=(
            "Recebe uma foto de rua e devolve máscaras, profundidade métrica, "
            "distância 3D mínima estimada e nível de risco conservador."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.prontos = False
    app.state.device = device.tipo if device else "indisponivel"

    instalar_handlers(app)

    if settings.origens_cors:
        origens = settings.origens_cors
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origens,
            allow_credentials="*" not in origens,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "X-API-Key"],
        )

    app.include_router(health.router)
    app.include_router(analisar.router)
    app.include_router(auth.router)
    app.include_router(usuarios.router)
    app.include_router(ocorrencias.router)

    # Interface web estática: mesma origem da API, sem build de frontend.
    app.mount(
        "/ui",
        _ArquivosInterface(directory=DIR_FRONTEND, html=True),
        name="ui",
    )

    @app.get("/", include_in_schema=False)
    async def raiz() -> RedirectResponse:
        return RedirectResponse(url="/ui/")

    return app
