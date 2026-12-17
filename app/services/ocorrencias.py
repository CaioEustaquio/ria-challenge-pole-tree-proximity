"""Regras de negócio das ocorrências, incluindo quem pode ver e alterar o quê."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from app.banco import Banco, formatar_data
from app.config import Settings
from app.erros import ErroNaoEncontrado, ErroParametros
from app.repositorios import ocorrencias as repo
from app.schemas import (
    AnaliseOcorrencia,
    OcorrenciaResposta,
    StatusOcorrencia,
    UsuarioResposta,
)
from app.services.armazenamento import ArmazenamentoImagens
from app.services.processador import ProcessadorAnalises
from app.utils.imagem import preparar_imagem

LOGGER = logging.getLogger(__name__)

DESCRICAO_MAX = 2000


class ServicoOcorrencias:
    def __init__(
        self,
        *,
        banco: Banco,
        armazenamento: ArmazenamentoImagens,
        settings: Settings,
        processador: ProcessadorAnalises | None,
    ) -> None:
        self._banco = banco
        self._armazenamento = armazenamento
        self._settings = settings
        self._processador = processador

    def registrar(
        self,
        usuario: UsuarioResposta,
        *,
        dados_foto: bytes,
        content_type: str | None,
        description: str,
        latitude: float,
        longitude: float,
        location_accuracy: float | None,
        location_captured_at: datetime | None,
    ) -> OcorrenciaResposta:
        description = description.strip()
        if not 1 <= len(description) <= DESCRICAO_MAX:
            raise ErroParametros(
                f"A descrição é obrigatória e deve ter até {DESCRICAO_MAX} caracteres."
            )
        # Mesma validação usada pela análise: garante que a foto será processável.
        preparar_imagem(
            dados_foto,
            content_type=content_type,
            focal_length_px_app=None,
            device_model=None,
            settings=self._settings,
        )
        chave = self._armazenamento.salvar_foto(dados_foto)
        try:
            with self._banco.transacao() as con:
                ticket_id = repo.inserir(
                    con,
                    user_id=usuario.id,
                    description=description,
                    image_path=chave,
                    latitude=latitude,
                    longitude=longitude,
                    location_accuracy=location_accuracy,
                    location_captured_at=(
                        formatar_data(location_captured_at)
                        if location_captured_at
                        else None
                    ),
                )
                linha = repo.buscar(con, ticket_id)
        except BaseException:
            self._armazenamento.apagar_foto(chave)
            raise
        if self._processador is not None:
            self._processador.acordar()
        LOGGER.info(
            "ocorrência registrada",
            extra={"evento": "ocorrencia_registrada", "detalhe": {"id": ticket_id}},
        )
        return self._montar(linha)

    def listar(
        self,
        usuario: UsuarioResposta,
        *,
        status: StatusOcorrencia | None,
        antes_de: int | None,
        limite: int,
    ) -> list[OcorrenciaResposta]:
        with self._banco.conectar() as con:
            linhas = repo.listar(
                con,
                user_id=usuario.id if usuario.role == "USER" else None,
                status=status,
                antes_de=antes_de,
                limite=limite,
            )
        return [self._montar(linha) for linha in linhas]

    def detalhar(self, usuario: UsuarioResposta, ticket_id: int) -> OcorrenciaResposta:
        with self._banco.conectar() as con:
            return self._montar(self._buscar_visivel(con, usuario, ticket_id))

    def alterar_status(
        self, usuario: UsuarioResposta, ticket_id: int, status: StatusOcorrencia
    ) -> OcorrenciaResposta:
        with self._banco.transacao() as con:
            self._buscar_visivel(con, usuario, ticket_id)
            repo.atualizar_status(con, ticket_id, status)
            return self._montar(repo.buscar(con, ticket_id))

    def excluir(self, usuario: UsuarioResposta, ticket_id: int) -> None:
        with self._banco.transacao() as con:
            linha = self._buscar_visivel(con, usuario, ticket_id)
            repo.apagar(con, ticket_id)
        self._armazenamento.apagar_foto(linha["image_path"])

    def arquivo_foto(
        self, usuario: UsuarioResposta, ticket_id: int, *, miniatura: bool
    ) -> Path:
        with self._banco.conectar() as con:
            chave = self._buscar_visivel(con, usuario, ticket_id)["image_path"]
        if miniatura:
            chave = self._armazenamento.chave_miniatura(chave)
        return self._arquivo(chave)

    def arquivo_profundidade(self, usuario: UsuarioResposta, ticket_id: int) -> Path:
        with self._banco.conectar() as con:
            chave = self._buscar_visivel(con, usuario, ticket_id)["depth_image_path"]
        if chave is None:
            raise ErroNaoEncontrado("Mapa de profundidade não disponível.")
        return self._arquivo(chave)

    def _arquivo(self, chave: str) -> Path:
        caminho = self._armazenamento.caminho(chave)
        if not caminho.is_file():
            LOGGER.error(
                "imagem ausente no armazenamento",
                extra={"evento": "imagem_ausente", "caminho": chave},
            )
            raise ErroNaoEncontrado("Imagem não encontrada.")
        return caminho

    @staticmethod
    def _buscar_visivel(
        con: sqlite3.Connection, usuario: UsuarioResposta, ticket_id: int
    ) -> sqlite3.Row:
        linha = repo.buscar(con, ticket_id)
        # 404 também para ocorrência alheia: não revela que o registro existe.
        if linha is None or (usuario.role == "USER" and linha["user_id"] != usuario.id):
            raise ErroNaoEncontrado("Ocorrência não encontrada.")
        return linha

    def _montar(self, linha: sqlite3.Row) -> OcorrenciaResposta:
        dados = dict(linha)
        base = f"/v1/ocorrencias/{dados['id']}"
        detections = dados.get("detections")
        return OcorrenciaResposta(
            **{
                campo: dados[campo]
                for campo in OcorrenciaResposta.model_fields
                if campo in dados
            },
            image_url=f"{base}/foto",
            thumbnail_url=f"{base}/foto?miniatura=true",
            analysis=AnaliseOcorrencia(
                analysis_status=dados["analysis_status"],
                risk_level=dados["risk_level"],
                tree_detected=dados["tree_detected"],
                pole_detected=dados["pole_detected"],
                wires_detected=dados["wires_detected"],
                proximity_status=dados["proximity_status"],
                # A estimativa fica no banco, mas só sai quando o método estiver
                # validado em campo (DISTANCIA_VALIDADA).
                estimated_distance_meters=(
                    dados["estimated_distance_meters"]
                    if self._settings.distancia_validada
                    else None
                ),
                depth_image_url=(
                    f"{base}/profundidade" if dados["depth_image_path"] else None
                ),
                detections=json.loads(detections) if detections else None,
                created_at=dados["analysis_created_at"],
                updated_at=dados["analysis_updated_at"],
            ),
        )
