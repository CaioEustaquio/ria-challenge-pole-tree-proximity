"""Processamento das análises em segundo plano, dentro do próprio backend.

A fila é a tabela ``ticket_analysis``: nada se perde se o processo reiniciar e o
MVP dispensa Redis/Celery. Uma única thread basta, pois a inferência é serializada.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import uuid

from app.banco import Banco
from app.repositorios import ocorrencias as repo
from app.schemas import RespostaAnalise
from app.services.analise import ServicoAnalise
from app.services.armazenamento import ArmazenamentoImagens

LOGGER = logging.getLogger(__name__)

MAX_TENTATIVAS = 3
_INTERVALO_VERIFICACAO_S = 30.0
_ESPERA_ENCERRAMENTO_S = 10.0

_RISCO = {
    "alto": "HIGH",
    "medio": "MEDIUM",
    "baixo": "LOW",
    "indeterminado": "UNDETERMINED",
}
# A proximidade usa a mesma faixa conservadora (distância - incerteza) do risco.
_PROXIMIDADE = {
    "alto": "NEAR",
    "medio": "MODERATE",
    "baixo": "FAR",
    "indeterminado": "UNDETERMINED",
}
_AVISOS_DE_FALHA = {"falha_segmentacao", "falha_profundidade", "falha_geometria"}


class ProcessadorAnalises:
    def __init__(
        self,
        *,
        banco: Banco,
        armazenamento: ArmazenamentoImagens,
        servico: ServicoAnalise,
    ) -> None:
        self._banco = banco
        self._armazenamento = armazenamento
        self._servico = servico
        self._sinal = threading.Event()
        self._parar = threading.Event()
        self._thread = threading.Thread(
            target=self._executar, name="processador-analises", daemon=True
        )

    def iniciar(self) -> None:
        with self._banco.transacao() as con:
            repo.recuperar_interrompidas(con, max_tentativas=MAX_TENTATIVAS)
        self._thread.start()

    def acordar(self) -> None:
        self._sinal.set()

    def encerrar(self) -> None:
        self._parar.set()
        self._sinal.set()
        self._thread.join(timeout=_ESPERA_ENCERRAMENTO_S)

    def _executar(self) -> None:
        while not self._parar.is_set():
            self._sinal.clear()
            try:
                while not self._parar.is_set() and self._processar_proxima():
                    pass
            except Exception:
                LOGGER.exception(
                    "falha no processador de análises",
                    extra={"evento": "falha_processador"},
                )
            self._sinal.wait(_INTERVALO_VERIFICACAO_S)

    def _processar_proxima(self) -> bool:
        with self._banco.transacao() as con:
            item = repo.reservar_proxima(con)
        if item is None:
            return False

        ticket_id, chave = item["ticket_id"], item["image_path"]
        try:
            resposta = self._servico.processar(
                dados=self._armazenamento.caminho(chave).read_bytes(),
                content_type="image/jpeg",
                focal_length_px=None,
                device_model=None,
                id_analise=str(uuid.uuid4()),
                incluir_mapa_profundidade=True,
            )
            self._salvar(ticket_id, chave, resposta)
        except Exception:
            LOGGER.exception(
                "falha ao analisar ocorrência",
                extra={
                    "evento": "falha_analise_ocorrencia",
                    "detalhe": {"id": ticket_id},
                },
            )
            with self._banco.transacao() as con:
                repo.salvar_analise(con, ticket_id, analysis_status="FAILED")
        return True

    def _salvar(self, ticket_id: int, chave: str, resposta: RespostaAnalise) -> None:
        avisos = set(resposta.avisos)
        segmentou = "falha_segmentacao" not in avisos
        falhou = bool(avisos & _AVISOS_DE_FALHA)
        deteccoes = resposta.deteccoes

        chave_profundidade = None
        if resposta.imagem_profundidade is not None:
            png = base64.b64decode(resposta.imagem_profundidade.data_url.split(",", 1)[1])
            chave_profundidade = self._armazenamento.salvar_profundidade(chave, png)

        with self._banco.transacao() as con:
            existe = repo.salvar_analise(
                con,
                ticket_id,
                analysis_status="FAILED" if falhou else "COMPLETED",
                risk_level=None if falhou else _RISCO[resposta.risco],
                proximity_status=None if falhou else _PROXIMIDADE[resposta.risco],
                tree_detected=bool(deteccoes.vegetacao) if segmentou else None,
                pole_detected=bool(deteccoes.poste) if segmentou else None,
                wires_detected=bool(deteccoes.fio) if segmentou else None,
                estimated_distance_meters=resposta.distancia_min_m,
                detections=(
                    json.dumps(
                        {
                            "imagem": resposta.imagem.model_dump(),
                            **deteccoes.model_dump(),
                        }
                    )
                    if segmentou
                    else None
                ),
                depth_image_path=chave_profundidade,
            )
        if not existe:  # ocorrência excluída durante o processamento
            self._armazenamento.apagar_foto(chave)
        LOGGER.info(
            "análise da ocorrência concluída",
            extra={
                "evento": "analise_ocorrencia_concluida",
                "detalhe": {"id": ticket_id},
                "status": "falhou" if falhou else "ok",
                "risco": resposta.risco,
            },
        )
