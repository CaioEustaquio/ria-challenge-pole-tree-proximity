"""Fábrica da aplicação FastAPI, com injeção de serviços para testes."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.erros import ErroConfiguracao, instalar_handlers
from app.logs import configurar_logs
from app.routers import analisar, health
from app.services.analise import ServicoAnalise
from app.services.profundidade import criar_estimador
from app.services.profundidade.base import EstimadorProfundidade
from app.services.segmentacao import SegmentadorYOLO
from app.utils.device import InfoDispositivo, selecionar_dispositivo

LOGGER = logging.getLogger(__name__)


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

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.prontos = False
        app.state.servico = None
        app.state.segmentador = None
        app.state.estimador = None

        try:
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

    # Interface web estática: mesma origem da API, sem build de frontend.
    interface_dir = Path(__file__).resolve().parent / "static"
    app.mount(
        "/ui",
        StaticFiles(directory=interface_dir, html=True),
        name="ui",
    )

    @app.get("/", include_in_schema=False)
    async def raiz() -> RedirectResponse:
        return RedirectResponse(url="/ui/")

    return app
