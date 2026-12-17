"""Migrations, restrições e transações do SQLite."""

from __future__ import annotations

import sqlite3

import pytest

from app.banco import Banco


@pytest.fixture
def banco(tmp_path) -> Banco:
    banco = Banco(tmp_path / "sub" / "teste.db")
    banco.migrar()
    return banco


def _inserir_usuario(con, username="ana"):
    return con.execute(
        "INSERT INTO users (name, username, password_hash, role, created_at, updated_at) "
        "VALUES ('Ana', ?, 'x', 'USER', 'agora', 'agora')",
        (username,),
    ).lastrowid


def test_migrar_cria_tabelas_e_e_idempotente(banco):
    with banco.conectar() as con:
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "tickets", "ticket_analysis", "sessions"} <= tabelas
    assert banco.migrar() == []


def test_migration_com_erro_e_desfeita_por_inteiro(banco, tmp_path):
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    (pasta / "0002_ruim.sql").write_text("CREATE TABLE nova (id INTEGER); INVALIDO;")
    with pytest.raises(sqlite3.Error):
        banco.migrar(pasta)
    with banco.conectar() as con:
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name='nova'").fetchone()
        assert con.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 1


def test_username_unico_sem_diferenciar_maiusculas(banco):
    with banco.transacao() as con:
        _inserir_usuario(con, "ana")
    with pytest.raises(sqlite3.IntegrityError), banco.transacao() as con:
        _inserir_usuario(con, "ANA")


@pytest.mark.parametrize(
    ("user_id", "latitude", "status"),
    [(999, 0, "OPEN"), (1, 91, "OPEN"), (1, None, "OPEN"), (1, 0, "INVALIDO")],
)
def test_restricoes_de_tickets(banco, user_id, latitude, status):
    with banco.transacao() as con:
        _inserir_usuario(con)
    with pytest.raises(sqlite3.IntegrityError), banco.transacao() as con:
        con.execute(
            "INSERT INTO tickets (user_id, description, image_path, latitude, longitude, "
            "status, created_at, updated_at) VALUES (?, 'd', 'i', ?, 0, ?, 'a', 'a')",
            (user_id, latitude, status),
        )


def test_transacao_desfaz_tudo_em_erro(banco):
    with pytest.raises(RuntimeError), banco.transacao() as con:
        _inserir_usuario(con)
        raise RuntimeError
    with banco.conectar() as con:
        assert con.execute("SELECT count(*) FROM users").fetchone()[0] == 0
