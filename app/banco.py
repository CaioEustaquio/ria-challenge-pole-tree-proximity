"""Acesso ao SQLite: conexões, transações e migrations."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

LOGGER = logging.getLogger(__name__)

DIR_MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def agora() -> str:
    """Instante atual em UTC; em texto, a ordem alfabética é a cronológica."""
    return formatar_data(datetime.now(UTC))


def formatar_data(valor: datetime) -> str:
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Banco:
    """Abre uma conexão curta por operação (sqlite3 não compartilha entre threads)."""

    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho

    @contextmanager
    def conectar(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.caminho, timeout=10, isolation_level=None)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys = ON")
            yield con
        finally:
            con.close()

    @contextmanager
    def transacao(self) -> Iterator[sqlite3.Connection]:
        with self.conectar() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                con.rollback()
                raise
            con.commit()

    def migrar(self, diretorio: Path = DIR_MIGRATIONS) -> list[str]:
        """Aplica, em ordem, os arquivos .sql ainda não registrados."""
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        aplicadas: list[str] = []
        with self.conectar() as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version TEXT PRIMARY KEY, applied_at DATETIME NOT NULL)"
            )
            feitas = {
                linha["version"]
                for linha in con.execute("SELECT version FROM schema_migrations")
            }
            for arquivo in sorted(diretorio.glob("*.sql")):
                versao = arquivo.stem
                if versao in feitas:
                    continue
                # executescript não aceita parâmetros; a versão vem do nome do
                # arquivo, que é controlado pelo repositório.
                registro = (
                    "INSERT INTO schema_migrations (version, applied_at) "
                    f"VALUES ('{versao}', '{agora()}');"
                )
                try:
                    con.executescript(
                        f"BEGIN;\n{arquivo.read_text(encoding='utf-8')}\n{registro}\nCOMMIT;"
                    )
                except sqlite3.Error:
                    if con.in_transaction:
                        con.rollback()
                    raise
                aplicadas.append(versao)
                LOGGER.info(
                    "migration aplicada",
                    extra={"evento": "migration_aplicada", "detalhe": versao},
                )
        return aplicadas
