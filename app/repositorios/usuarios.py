"""Consultas SQL de usuários e sessões."""

from __future__ import annotations

import sqlite3

from app.banco import agora

_PUBLICOS = "id, name, username, role, created_at, updated_at"


def inserir(
    con: sqlite3.Connection, *, name: str, username: str, password_hash: str, role: str
) -> sqlite3.Row:
    momento = agora()
    cursor = con.execute(
        "INSERT INTO users (name, username, password_hash, role, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (name, username, password_hash, role, momento, momento),
    )
    return con.execute(
        f"SELECT {_PUBLICOS} FROM users WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()


def listar(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute(f"SELECT {_PUBLICOS} FROM users ORDER BY name, id").fetchall()


def buscar_com_hash(con: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def inserir_sessao(
    con: sqlite3.Connection, *, token_hash: str, user_id: int, expires_at: str
) -> None:
    momento = agora()
    con.execute("DELETE FROM sessions WHERE expires_at <= ?", (momento,))
    con.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) "
        "VALUES (?, ?, ?, ?)",
        (token_hash, user_id, momento, expires_at),
    )


def buscar_por_sessao(con: sqlite3.Connection, token_hash: str) -> sqlite3.Row | None:
    return con.execute(
        "SELECT u.id, u.name, u.username, u.role, u.created_at, u.updated_at "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?",
        (token_hash, agora()),
    ).fetchone()


def apagar_sessao(con: sqlite3.Connection, token_hash: str) -> None:
    con.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
