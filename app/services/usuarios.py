"""Cadastro, senhas (scrypt) e sessões de login."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.banco import Banco, formatar_data
from app.erros import ErroAutenticacao, ErroConflito, ErroParametros
from app.repositorios import usuarios as repo
from app.schemas import PerfilAcesso, UsuarioResposta

_N, _R, _P = 2**14, 8, 5
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,49}")
SENHA_MIN, SENHA_MAX = 8, 128


def _scrypt(senha: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=n, r=r, p=p, dklen=32)


def gerar_hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    resumo = _scrypt(senha, sal, _N, _R, _P)
    sal_b64, resumo_b64 = (base64.b64encode(x).decode("ascii") for x in (sal, resumo))
    return f"scrypt${_N}${_R}${_P}${sal_b64}${resumo_b64}"


def conferir_senha(senha: str, armazenado: str) -> bool:
    _, n, r, p, sal, resumo = armazenado.split("$")
    calculado = _scrypt(senha, base64.b64decode(sal), int(n), int(r), int(p))
    return hmac.compare_digest(calculado, base64.b64decode(resumo))


# Conferido quando o usuário não existe, para o tempo de resposta não revelar isso.
_HASH_FICTICIO = gerar_hash_senha(secrets.token_urlsafe(16))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SessaoCriada:
    token: str
    usuario: UsuarioResposta


class ServicoUsuarios:
    def __init__(self, banco: Banco, *, sessao_horas: float) -> None:
        self._banco = banco
        self._duracao = timedelta(hours=sessao_horas)

    def criar(
        self, *, name: str, username: str, password: str, role: PerfilAcesso
    ) -> UsuarioResposta:
        name = name.strip()
        username = username.strip().lower()
        if not 1 <= len(name) <= 120:
            raise ErroParametros("O nome deve ter entre 1 e 120 caracteres.")
        if not _USERNAME.fullmatch(username):
            raise ErroParametros(
                "O usuário deve ter de 3 a 50 caracteres: letras sem acento, números, "
                "ponto, hífen ou sublinhado."
            )
        if not SENHA_MIN <= len(password) <= SENHA_MAX:
            raise ErroParametros(
                f"A senha deve ter entre {SENHA_MIN} e {SENHA_MAX} caracteres."
            )
        senha_hash = gerar_hash_senha(password)
        try:
            with self._banco.transacao() as con:
                linha = repo.inserir(
                    con, name=name, username=username, password_hash=senha_hash, role=role
                )
        except sqlite3.IntegrityError as exc:
            if "users.username" not in str(exc):
                raise
            raise ErroConflito(f"O usuário {username!r} já existe.") from exc
        return UsuarioResposta(**linha)

    def listar(self) -> list[UsuarioResposta]:
        with self._banco.conectar() as con:
            return [UsuarioResposta(**linha) for linha in repo.listar(con)]

    def entrar(self, username: str, password: str) -> SessaoCriada:
        with self._banco.conectar() as con:
            linha = repo.buscar_com_hash(con, username.strip().lower())
        confere = conferir_senha(
            password, linha["password_hash"] if linha else _HASH_FICTICIO
        )
        if linha is None or not confere:
            raise ErroAutenticacao("Usuário ou senha incorretos.")

        token = secrets.token_urlsafe(32)
        expira = formatar_data(datetime.now(UTC) + self._duracao)
        with self._banco.transacao() as con:
            repo.inserir_sessao(
                con, token_hash=_hash_token(token), user_id=linha["id"], expires_at=expira
            )
        dados = {campo: linha[campo] for campo in UsuarioResposta.model_fields}
        return SessaoCriada(token=token, usuario=UsuarioResposta(**dados))

    def da_sessao(self, token: str) -> UsuarioResposta | None:
        with self._banco.conectar() as con:
            linha = repo.buscar_por_sessao(con, _hash_token(token))
        return UsuarioResposta(**linha) if linha else None

    def sair(self, token: str) -> None:
        with self._banco.transacao() as con:
            repo.apagar_sessao(con, _hash_token(token))
