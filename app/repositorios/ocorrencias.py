"""Consultas SQL de ocorrências (tickets) e de suas análises."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.banco import agora

_RESUMO = """
    t.id, t.user_id, u.username, t.description, t.image_path, t.latitude, t.longitude,
    t.location_accuracy, t.location_captured_at, t.status, t.created_at, t.updated_at,
    a.analysis_status, a.risk_level, a.tree_detected, a.pole_detected, a.wires_detected,
    a.proximity_status, a.estimated_distance_meters, a.depth_image_path,
    a.created_at AS analysis_created_at, a.updated_at AS analysis_updated_at
"""
_ORIGEM = """
    FROM tickets t
    JOIN users u ON u.id = t.user_id
    JOIN ticket_analysis a ON a.ticket_id = t.id
"""


def inserir(
    con: sqlite3.Connection,
    *,
    user_id: int,
    description: str,
    image_path: str,
    latitude: float,
    longitude: float,
    location_accuracy: float | None,
    location_captured_at: str | None,
) -> int:
    """Grava a ocorrência e sua análise pendente. Chame dentro de uma transação."""
    momento = agora()
    ticket_id = con.execute(
        "INSERT INTO tickets (user_id, description, image_path, latitude, longitude, "
        "location_accuracy, location_captured_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            description,
            image_path,
            latitude,
            longitude,
            location_accuracy,
            location_captured_at,
            momento,
            momento,
        ),
    ).lastrowid
    con.execute(
        "INSERT INTO ticket_analysis (ticket_id, created_at, updated_at) VALUES (?, ?, ?)",
        (ticket_id, momento, momento),
    )
    return int(ticket_id)


def listar(
    con: sqlite3.Connection,
    *,
    user_id: int | None,
    status: str | None,
    antes_de: int | None,
    limite: int,
) -> list[sqlite3.Row]:
    filtros: list[str] = []
    valores: list[Any] = []
    for condicao, valor in (
        ("t.user_id = ?", user_id),
        ("t.status = ?", status),
        ("t.id < ?", antes_de),
    ):
        if valor is not None:
            filtros.append(condicao)
            valores.append(valor)
    onde = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return con.execute(
        f"SELECT {_RESUMO} {_ORIGEM} {onde} ORDER BY t.id DESC LIMIT ?",
        (*valores, limite),
    ).fetchall()


def buscar(con: sqlite3.Connection, ticket_id: int) -> sqlite3.Row | None:
    return con.execute(
        f"SELECT {_RESUMO}, a.detections {_ORIGEM} WHERE t.id = ?", (ticket_id,)
    ).fetchone()


def atualizar_status(con: sqlite3.Connection, ticket_id: int, status: str) -> None:
    con.execute(
        "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
        (status, agora(), ticket_id),
    )


def apagar(con: sqlite3.Connection, ticket_id: int) -> None:
    con.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))


def recuperar_interrompidas(con: sqlite3.Connection, *, max_tentativas: int) -> None:
    """No startup, devolve à fila o que estava em processamento quando o app parou."""
    con.execute(
        "UPDATE ticket_analysis SET updated_at = ?, analysis_status = "
        "CASE WHEN attempts >= ? THEN 'FAILED' ELSE 'PENDING' END "
        "WHERE analysis_status = 'PROCESSING'",
        (agora(), max_tentativas),
    )


def reservar_proxima(con: sqlite3.Connection) -> sqlite3.Row | None:
    """Marca a análise pendente mais antiga como PROCESSING e a devolve."""
    linha = con.execute(
        "SELECT a.ticket_id, t.image_path FROM ticket_analysis a "
        "JOIN tickets t ON t.id = a.ticket_id "
        "WHERE a.analysis_status = 'PENDING' ORDER BY a.id LIMIT 1"
    ).fetchone()
    if linha is not None:
        con.execute(
            "UPDATE ticket_analysis SET analysis_status = 'PROCESSING', "
            "attempts = attempts + 1, updated_at = ? WHERE ticket_id = ?",
            (agora(), linha["ticket_id"]),
        )
    return linha


def salvar_analise(
    con: sqlite3.Connection,
    ticket_id: int,
    *,
    analysis_status: str,
    risk_level: str | None = None,
    tree_detected: bool | None = None,
    pole_detected: bool | None = None,
    wires_detected: bool | None = None,
    proximity_status: str | None = None,
    estimated_distance_meters: float | None = None,
    detections: str | None = None,
    depth_image_path: str | None = None,
) -> bool:
    """Persiste o resultado. Devolve False se a ocorrência foi excluída antes."""
    cursor = con.execute(
        "UPDATE ticket_analysis SET analysis_status = ?, risk_level = ?, "
        "tree_detected = ?, pole_detected = ?, wires_detected = ?, proximity_status = ?, "
        "estimated_distance_meters = ?, detections = ?, depth_image_path = ?, "
        "updated_at = ? WHERE ticket_id = ?",
        (
            analysis_status,
            risk_level,
            tree_detected,
            pole_detected,
            wires_detected,
            proximity_status,
            estimated_distance_meters,
            detections,
            depth_image_path,
            agora(),
            ticket_id,
        ),
    )
    return cursor.rowcount > 0
