"""Orquestração do pipeline de análise de uma foto."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.config import Settings
from app.schemas import (
    Deteccao,
    Deteccoes,
    ImagemInfo,
    ImagemProfundidade,
    RespostaAnalise,
    TemposMs,
)
from app.services.geometria import (
    combinar_incerteza,
    corrigir_profundidade_fio,
    distancia_minima_3d,
    retroprojetar,
)
from app.services.profundidade.base import EstimadorProfundidade
from app.services.risco import (
    RISCO_INDETERMINADO,
    classificar_risco,
)
from app.services.segmentacao import ResultadoSegmentacao, SegmentadorYOLO
from app.utils.device import InfoDispositivo
from app.utils.imagem import (
    ImagemPreparada,
    preparar_imagem,
    renderizar_mapa_profundidade,
    salvar_imagem_sem_exif,
)

LOGGER = logging.getLogger(__name__)

AVISO_SEGURANCA = (
    "Não se aproxime da rede elétrica nem pode vegetação próxima a ela. "
    "Esta estimativa é um apoio à decisão e não substitui inspeção por "
    "profissional habilitado."
)


@dataclass
class _ResultadoParcial:
    deteccoes: Deteccoes
    avisos: list[str] = field(default_factory=list)
    scores_por_papel: dict[str, list[float]] = field(default_factory=dict)


class ServicoAnalise:
    """Executa decode, segmentação, profundidade, geometria e risco.

    A inferência é serializada por um lock de processo para evitar concorrência
    excessiva na GPU. O FastAPI chama ``processar`` fora do event loop.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        segmentador: SegmentadorYOLO,
        estimador: EstimadorProfundidade,
        device: InfoDispositivo,
    ) -> None:
        self._settings = settings
        self._segmentador = segmentador
        self._estimador = estimador
        self._device = device
        self._lock = threading.Lock()

    def _novo_resultado(
        self,
        *,
        id_analise: str,
        imagem: ImagemPreparada,
        deteccoes: Deteccoes,
        risco: str,
        distancia: float | None,
        incerteza: float | None,
        confianca: float,
        focal_origem: str,
        dispositivo: str,
        tempo_segmentacao: int,
        tempo_profundidade: int,
        tempo_geometria: int,
        inicio: float,
        avisos: list[str],
        imagem_profundidade: ImagemProfundidade | None = None,
    ) -> RespostaAnalise:
        total = max(0, int(round((time.perf_counter() - inicio) * 1000)))
        return RespostaAnalise(
            id_analise=id_analise,
            risco=risco,  # type: ignore[arg-type]
            distancia_min_m=distancia,
            incerteza_m=incerteza,
            confianca=confianca,
            deteccoes=deteccoes,
            imagem=ImagemInfo(
                largura=imagem.largura_original,
                altura=imagem.altura_original,
            ),
            focal_origem=focal_origem,  # type: ignore[arg-type]
            modelo_profundidade=self._estimador.nome,
            dispositivo=dispositivo,
            tempo_ms=TemposMs(
                segmentacao=tempo_segmentacao,
                profundidade=tempo_profundidade,
                geometria=tempo_geometria,
                total=total,
            ),
            avisos=list(dict.fromkeys(avisos)),
            aviso_seguranca=AVISO_SEGURANCA,
            imagem_profundidade=imagem_profundidade,
        )

    def _agrupar_deteccoes(
        self, resultado: ResultadoSegmentacao, shape_imagem: tuple[int, int]
    ) -> tuple[_ResultadoParcial, dict[str, np.ndarray]]:
        grupos: dict[str, list[Any]] = {"vegetacao": [], "fio": [], "poste": []}
        scores: dict[str, list[float]] = {"vegetacao": [], "fio": [], "poste": []}
        for deteccao in resultado.deteccoes:
            grupos.setdefault(deteccao.papel, []).append(deteccao)
            scores.setdefault(deteccao.papel, []).append(deteccao.score)

        deteccoes_json = Deteccoes(
            vegetacao=[
                Deteccao(poligono=d.poligono, score=round(d.score, 4))
                for d in grupos["vegetacao"]
            ],
            fio=[
                Deteccao(poligono=d.poligono, score=round(d.score, 4))
                for d in grupos["fio"]
            ],
            poste=[
                Deteccao(poligono=d.poligono, score=round(d.score, 4))
                for d in grupos["poste"]
            ],
        )

        mascaras: dict[str, np.ndarray] = {}
        for papel in ("vegetacao", "fio"):
            uniao = np.zeros(shape_imagem, dtype=bool)
            for deteccao in grupos[papel]:
                uniao |= deteccao.mascara.astype(bool)
            mascaras[papel] = uniao
        return (
            _ResultadoParcial(
                deteccoes=deteccoes_json,
                avisos=list(resultado.avisos),
                scores_por_papel=scores,
            ),
            mascaras,
        )

    def _indeterminado(
        self,
        *,
        id_analise: str,
        imagem: ImagemPreparada,
        deteccoes: Deteccoes,
        avisos: list[str],
        inicio: float,
        tempo_segmentacao: int = 0,
        tempo_profundidade: int = 0,
        tempo_geometria: int = 0,
        focal_origem: str | None = None,
        dispositivo: str | None = None,
        imagem_profundidade: ImagemProfundidade | None = None,
    ) -> RespostaAnalise:
        origem = focal_origem or imagem.focal_origem or "indisponivel"
        return self._novo_resultado(
            id_analise=id_analise,
            imagem=imagem,
            deteccoes=deteccoes,
            risco=RISCO_INDETERMINADO,
            distancia=None,
            incerteza=None,
            confianca=0.0,
            focal_origem=origem,
            dispositivo=dispositivo or self._device.tipo,
            tempo_segmentacao=tempo_segmentacao,
            tempo_profundidade=tempo_profundidade,
            tempo_geometria=tempo_geometria,
            inicio=inicio,
            avisos=avisos,
            imagem_profundidade=imagem_profundidade,
        )

    def _gerar_imagem_profundidade(
        self, profundidade_m: np.ndarray, *, id_analise: str
    ) -> ImagemProfundidade | None:
        try:
            renderizado = renderizar_mapa_profundidade(
                profundidade_m,
                z_min=self._settings.profundidade_min_m,
                z_max=self._settings.profundidade_max_m,
            )
        except Exception as exc:  # pragma: no cover - proteção defensiva
            LOGGER.warning(
                "falha ao renderizar mapa de profundidade",
                extra={
                    "id_analise": id_analise,
                    "evento": "falha_render_profundidade",
                    "detalhe": f"{type(exc).__name__}: {exc}",
                },
            )
            return None
        if renderizado is None:
            return None
        return ImagemProfundidade(
            data_url=renderizado.data_url,
            largura=renderizado.largura,
            altura=renderizado.altura,
            profundidade_min_m=renderizado.profundidade_min_m,
            profundidade_max_m=renderizado.profundidade_max_m,
            escala=renderizado.escala,  # type: ignore[arg-type]
        )

    def processar(
        self,
        *,
        dados: bytes,
        content_type: str | None,
        focal_length_px: float | None,
        device_model: str | None,
        id_analise: str,
        incluir_mapa_profundidade: bool = False,
    ) -> RespostaAnalise:
        inicio = time.perf_counter()
        imagem = preparar_imagem(
            dados,
            content_type=content_type,
            focal_length_px_app=focal_length_px,
            device_model=device_model,
            settings=self._settings,
        )
        avisos: list[str] = list(imagem.avisos)

        # Segmentação
        t0 = time.perf_counter()
        try:
            with self._lock:
                segmentacao = self._segmentador.segmentar(
                    imagem.rgb,
                    largura_original=imagem.largura_original,
                    altura_original=imagem.altura_original,
                    escala_x=imagem.escala_x,
                    escala_y=imagem.escala_y,
                )
        except Exception as exc:
            LOGGER.exception(
                "falha na segmentação",
                extra={
                    "id_analise": id_analise,
                    "evento": "falha_segmentacao",
                    "detalhe": f"{type(exc).__name__}: {exc}",
                },
            )
            tempo_seg = int(round((time.perf_counter() - t0) * 1000))
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=Deteccoes(),
                avisos=avisos + ["falha_segmentacao"],
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                dispositivo=self._device.tipo,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta
        tempo_seg = int(round((time.perf_counter() - t0) * 1000))

        parcial, mascaras = self._agrupar_deteccoes(
            segmentacao, imagem.rgb.shape[:2]
        )
        avisos.extend(parcial.avisos)
        deteccoes = parcial.deteccoes
        scores = parcial.scores_por_papel

        faltantes = [
            papel for papel in ("vegetacao", "fio") if not scores.get(papel)
        ]
        if faltantes:
            for papel in faltantes:
                avisos.append(f"{papel}_ausente")
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=deteccoes,
                avisos=avisos,
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                dispositivo=segmentacao.dispositivo or self._device.tipo,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta

        # Profundidade
        t0 = time.perf_counter()
        try:
            with self._lock:
                profundidade = self._estimador.estimar(
                    imagem.rgb, imagem.focal_px_work
                )
        except Exception as exc:
            LOGGER.exception(
                "falha na estimativa de profundidade",
                extra={
                    "id_analise": id_analise,
                    "evento": "falha_profundidade",
                    "detalhe": f"{type(exc).__name__}: {exc}",
                },
            )
            tempo_prof = int(round((time.perf_counter() - t0) * 1000))
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=deteccoes,
                avisos=avisos + ["falha_profundidade"],
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                tempo_profundidade=tempo_prof,
                dispositivo=segmentacao.dispositivo or self._device.tipo,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta
        tempo_prof = int(round((time.perf_counter() - t0) * 1000))
        avisos.extend(profundidade.avisos)

        imagem_profundidade = (
            self._gerar_imagem_profundidade(
                profundidade.profundidade_m, id_analise=id_analise
            )
            if incluir_mapa_profundidade
            else None
        )

        if not profundidade.metrica:
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=deteccoes,
                avisos=avisos + ["profundidade_nao_metrica"],
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                tempo_profundidade=tempo_prof,
                dispositivo=profundidade.dispositivo,
                imagem_profundidade=imagem_profundidade,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta

        focal_px = imagem.focal_px_work
        if imagem.focal_origem is not None:
            focal_origem = imagem.focal_origem
        elif profundidade.focal_px is not None:
            focal_px = profundidade.focal_px
            focal_origem = "estimada_pelo_modelo"
        else:
            focal_origem = "indisponivel"

        if focal_px is None or not np.isfinite(focal_px) or focal_px <= 0:
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=deteccoes,
                avisos=avisos + ["focal_ausente"],
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                tempo_profundidade=tempo_prof,
                focal_origem="indisponivel",
                dispositivo=profundidade.dispositivo,
                imagem_profundidade=imagem_profundidade,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta

        # Geometria
        t0 = time.perf_counter()
        try:
            profundidade_fio, avisos_fio = corrigir_profundidade_fio(
                profundidade.profundidade_m,
                mascaras["fio"],
                estrategia=self._settings.estrategia_profundidade_fio,
                raio_px=self._settings.raio_mediana_fio_px,
                z_min=self._settings.profundidade_min_m,
                z_max=self._settings.profundidade_max_m,
            )
            avisos.extend(avisos_fio)
            nuvem_veg = retroprojetar(
                mascaras["vegetacao"],
                profundidade.profundidade_m,
                focal_px=float(focal_px),
                max_pontos=self._settings.max_pontos_por_papel,
                z_min=self._settings.profundidade_min_m,
                z_max=self._settings.profundidade_max_m,
            )
            nuvem_fio = retroprojetar(
                mascaras["fio"],
                profundidade_fio,
                focal_px=float(focal_px),
                max_pontos=self._settings.max_pontos_por_papel,
                z_min=self._settings.profundidade_min_m,
                z_max=self._settings.profundidade_max_m,
            )
            if (
                nuvem_veg.pontos.shape[0] < self._settings.min_pontos_geometria
            ):
                avisos.append("vegetacao_sem_pontos_validos")
            if nuvem_fio.pontos.shape[0] < self._settings.min_pontos_geometria:
                avisos.append("fio_sem_pontos_validos")
            if (
                "vegetacao_sem_pontos_validos" in avisos
                or "fio_sem_pontos_validos" in avisos
            ):
                tempo_geo = int(round((time.perf_counter() - t0) * 1000))
                resposta = self._indeterminado(
                    id_analise=id_analise,
                    imagem=imagem,
                    deteccoes=deteccoes,
                    avisos=avisos,
                    inicio=inicio,
                    tempo_segmentacao=tempo_seg,
                    tempo_profundidade=tempo_prof,
                    tempo_geometria=tempo_geo,
                    focal_origem=focal_origem,
                    dispositivo=profundidade.dispositivo,
                    imagem_profundidade=imagem_profundidade,
                )
                self._salvar_se_configurado(dados, id_analise, resposta.avisos)
                resposta.avisos = list(dict.fromkeys(resposta.avisos))
                return resposta

            distancia = distancia_minima_3d(
                nuvem_veg.pontos,
                nuvem_fio.pontos,
                percentil=self._settings.percentil_distancia,
                percentil_janela=self._settings.percentil_janela_dispersao,
            )
            avisos.extend(distancia.avisos)
            incerteza = combinar_incerteza(
                dispersao_m=distancia.dispersao_m,
                z_referencia_m=distancia.z_referencia_m,
                erro_relativo_profundidade=(
                    self._settings.erro_relativo_profundidade
                ),
            )
        except Exception as exc:
            LOGGER.exception(
                "falha na geometria",
                extra={
                    "id_analise": id_analise,
                    "evento": "falha_geometria",
                    "detalhe": f"{type(exc).__name__}: {exc}",
                },
            )
            tempo_geo = int(round((time.perf_counter() - t0) * 1000))
            resposta = self._indeterminado(
                id_analise=id_analise,
                imagem=imagem,
                deteccoes=deteccoes,
                avisos=avisos + ["falha_geometria"],
                inicio=inicio,
                tempo_segmentacao=tempo_seg,
                tempo_profundidade=tempo_prof,
                tempo_geometria=tempo_geo,
                focal_origem=focal_origem,
                dispositivo=profundidade.dispositivo,
                imagem_profundidade=imagem_profundidade,
            )
            self._salvar_se_configurado(dados, id_analise, resposta.avisos)
            resposta.avisos = list(dict.fromkeys(resposta.avisos))
            return resposta

        tempo_geo = int(round((time.perf_counter() - t0) * 1000))

        risco = classificar_risco(
            distancia_min_m=distancia.distancia_m,
            incerteza_m=incerteza,
            limiar_alto_m=self._settings.risco_limiar_alto_m,
            limiar_medio_m=self._settings.risco_limiar_medio_m,
        )
        if risco.risco == RISCO_INDETERMINADO:
            avisos.append(risco.motivo or "risco_indeterminado")

        score_veg = max(scores.get("vegetacao", [0.0]))
        score_fio = max(scores.get("fio", [0.0]))
        confianca = min(score_veg, score_fio)
        if focal_origem == "estimada_pelo_modelo":
            confianca *= self._settings.confianca_penalidade_focal_estimada
        if risco.risco == RISCO_INDETERMINADO:
            confianca = 0.0
        confianca = round(min(max(confianca, 0.0), 1.0), 4)

        resposta = self._novo_resultado(
            id_analise=id_analise,
            imagem=imagem,
            deteccoes=deteccoes,
            risco=risco.risco,
            distancia=round(float(distancia.distancia_m), 3),
            incerteza=round(float(incerteza), 3),
            confianca=confianca,
            focal_origem=focal_origem,
            dispositivo=profundidade.dispositivo,
            tempo_segmentacao=tempo_seg,
            tempo_profundidade=tempo_prof,
            tempo_geometria=tempo_geo,
            inicio=inicio,
            avisos=avisos,
            imagem_profundidade=imagem_profundidade,
        )
        self._salvar_se_configurado(dados, id_analise, resposta.avisos)
        resposta.avisos = list(dict.fromkeys(resposta.avisos))
        return resposta

    def _salvar_se_configurado(
        self, dados: bytes, id_analise: str, avisos: list[str]
    ) -> None:
        if not self._settings.salvar_imagens:
            return
        try:
            caminho = salvar_imagem_sem_exif(
                dados,
                id_analise=id_analise,
                diretorio=self._settings.dir_imagens,
            )
            LOGGER.info(
                "imagem salva sem EXIF",
                extra={
                    "id_analise": id_analise,
                    "evento": "imagem_salva",
                    "caminho": str(caminho),
                },
            )
        except Exception as exc:
            avisos.append("falha_ao_salvar_imagem")
            LOGGER.error(
                "falha ao salvar imagem",
                extra={
                    "id_analise": id_analise,
                    "evento": "falha_ao_salvar_imagem",
                    "detalhe": f"{type(exc).__name__}: {exc}",
                },
            )
