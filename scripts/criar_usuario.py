"""Cadastra um usuário pelo terminal. Use para criar o primeiro ADMIN.

    uv run python -m scripts.criar_usuario --nome "Maria Silva" --usuario maria.silva
"""

from __future__ import annotations

import argparse
import getpass
import sys

from app.banco import Banco
from app.config import Settings
from app.erros import ErroAPI
from app.services.usuarios import ServicoUsuarios


def main() -> int:
    parser = argparse.ArgumentParser(description="Cadastra um usuário do Tree2Wire.")
    parser.add_argument("--nome", required=True)
    parser.add_argument("--usuario", required=True)
    parser.add_argument(
        "--perfil", choices=("ADMIN", "OPERATOR", "USER"), default="ADMIN"
    )
    args = parser.parse_args()

    # A senha nunca vem por argumento: ficaria no histórico do shell.
    senha = getpass.getpass("Senha: ")
    if senha != getpass.getpass("Repita a senha: "):
        print("As senhas não conferem.", file=sys.stderr)
        return 1

    settings = Settings()
    banco = Banco(settings.caminho_banco)
    banco.migrar()
    try:
        usuario = ServicoUsuarios(banco, sessao_horas=settings.sessao_horas).criar(
            name=args.nome, username=args.usuario, password=senha, role=args.perfil
        )
    except ErroAPI as exc:
        print(exc.mensagem, file=sys.stderr)
        return 1
    print(f"Usuário {usuario.username} ({usuario.role}) criado em {banco.caminho}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
