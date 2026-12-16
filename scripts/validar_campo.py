#!/usr/bin/env python3
"""Valida a API contra medições de campo em CSV.

Formato esperado (cabeçalho configurável):
    arquivo_imagem,distancia_medida_m
    fotos/arvore1.jpg,2.35
    fotos/fio2.jpg,0.82

O script envia cada foto para POST /v1/analisar e calcula:
erro médio assinado, erro absoluto médio (MAE), RMSE, erro máximo absoluto,
percentil 95 do erro absoluto e cobertura da incerteza informada pela API.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import mimetypes
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

try:
    import httpx
except ModuleNotFoundError as exc:  # pragma: no cover - erro de ambiente
    raise SystemExit(
        "httpx não encontrado: você está usando o Python do sistema, não o ambiente "
        "do projeto (Python 3.12).\n"
        "Na raiz do projeto, rode 'uv sync' e execute com "
        "'uv run python scripts/validar_campo.py ...'.\n"
        "Não use 'python scripts/validar_campo.py' sem o uv."
    ) from exc

MIMES_ACEITOS = {"image/jpeg", "image/png", "image/jpg"}


@dataclass
class ResultadoLinha:
    linha: int
    arquivo: str
    distancia_medida_m: float | None
    distancia_predita_m: float | None
    incerteza_m: float | None
    risco: str | None
    erro_m: float | None
    dentro_da_incerteza: bool | None
    status: str
    detalhe: str | None = None


def percentil(valores: list[float], p: float) -> float | None:
    if not valores:
        return None
    ordenados = sorted(valores)
    if len(ordenados) == 1:
        return ordenados[0]
    posicao = (len(ordenados) - 1) * (p / 100.0)
    base = math.floor(posicao)
    teto = math.ceil(posicao)
    if base == teto:
        return ordenados[base]
    fracao = posicao - base
    return ordenados[base] * (1 - fracao) + ordenados[teto] * fracao


def calcular_metricas(pares: list[tuple[float, float]]) -> dict[str, Any]:
    """Calcula métricas de erro a partir de pares (medido, predito)."""
    erros = [predito - medido for medido, predito in pares]
    absolutos = [abs(erro) for erro in erros]
    if not erros:
        return {
            "n": 0,
            "erro_medio_m": None,
            "mae_m": None,
            "rmse_m": None,
            "erro_max_abs_m": None,
            "p95_erro_abs_m": None,
            "erro_relativo_empirico": None,
        }
    erro_relativo = [
        abs(erro) / abs(medido) if medido != 0 else None
        for (medido, _), erro in zip(pares, erros, strict=True)
    ]
    relativos = [valor for valor in erro_relativo if valor is not None]
    return {
        "n": len(erros),
        "erro_medio_m": sum(erros) / len(erros),
        "mae_m": sum(absolutos) / len(absolutos),
        "rmse_m": math.sqrt(sum(erro**2 for erro in erros) / len(erros)),
        "erro_max_abs_m": max(absolutos),
        "p95_erro_abs_m": percentil(absolutos, 95),
        "erro_relativo_empirico": (
            sum(relativos) / len(relativos) if relativos else None
        ),
    }


def _mime(caminho: Path) -> str:
    tipo, _ = mimetypes.guess_type(caminho.name)
    if tipo in MIMES_ACEITOS:
        return "image/jpeg" if tipo == "image/jpg" else tipo
    raise ValueError("extensão não reconhecida; use .jpg, .jpeg ou .png")


def _numero(texto: str | None) -> float | None:
    if texto is None or not str(texto).strip():
        return None
    return float(str(texto).strip().replace(",", "."))


def _processar_linha(
    cliente: httpx.Client,
    *,
    numero_linha: int,
    caminho: Path,
    medido: float | None,
    args: argparse.Namespace,
) -> ResultadoLinha:
    if not caminho.is_file():
        return ResultadoLinha(
            linha=numero_linha,
            arquivo=str(caminho),
            distancia_medida_m=medido,
            distancia_predita_m=None,
            incerteza_m=None,
            risco=None,
            erro_m=None,
            dentro_da_incerteza=None,
            status="falha",
            detalhe="arquivo não encontrado",
        )
    if medido is None:
        return ResultadoLinha(
            linha=numero_linha,
            arquivo=str(caminho),
            distancia_medida_m=None,
            distancia_predita_m=None,
            incerteza_m=None,
            risco=None,
            erro_m=None,
            dentro_da_incerteza=None,
            status="falha",
            detalhe="distância medida ausente",
        )

    dados: dict[str, str] = {}
    if args.focal_length_px is not None:
        dados["focal_length_px"] = str(args.focal_length_px)
    if args.device_model:
        dados["device_model"] = args.device_model

    try:
        resposta = cliente.post(
            "/v1/analisar",
            files={"file": (caminho.name, caminho.read_bytes(), _mime(caminho))},
            data=dados,
        )
    except httpx.HTTPError as exc:
        return ResultadoLinha(
            linha=numero_linha,
            arquivo=str(caminho),
            distancia_medida_m=medido,
            distancia_predita_m=None,
            incerteza_m=None,
            risco=None,
            erro_m=None,
            dentro_da_incerteza=None,
            status="falha",
            detalhe=f"erro HTTP: {exc}",
        )

    if resposta.status_code != 200:
        try:
            corpo = resposta.json()
            detalhe = f"{resposta.status_code} {corpo.get('erro')}: {corpo.get('mensagem')}"
        except Exception:
            detalhe = f"{resposta.status_code} {resposta.text[:200]}"
        return ResultadoLinha(
            linha=numero_linha,
            arquivo=str(caminho),
            distancia_medida_m=medido,
            distancia_predita_m=None,
            incerteza_m=None,
            risco=None,
            erro_m=None,
            dentro_da_incerteza=None,
            status="falha",
            detalhe=detalhe,
        )

    corpo = resposta.json()
    predito = corpo.get("distancia_min_m")
    incerteza = corpo.get("incerteza_m")
    risco = corpo.get("risco")
    if predito is None:
        return ResultadoLinha(
            linha=numero_linha,
            arquivo=str(caminho),
            distancia_medida_m=medido,
            distancia_predita_m=None,
            incerteza_m=incerteza,
            risco=risco,
            erro_m=None,
            dentro_da_incerteza=None,
            status="indeterminado",
            detalhe="; ".join(corpo.get("avisos", [])) or None,
        )

    erro = float(predito) - medido
    dentro = bool(
        incerteza is not None and abs(erro) <= float(incerteza)
    )
    return ResultadoLinha(
        linha=numero_linha,
        arquivo=str(caminho),
        distancia_medida_m=medido,
        distancia_predita_m=float(predito),
        incerteza_m=float(incerteza) if incerteza is not None else None,
        risco=risco,
        erro_m=erro,
        dentro_da_incerteza=dentro,
        status="ok",
    )


def _imprimir_resumo(resultados: list[ResultadoLinha], metricas: dict[str, Any]) -> None:
    print(
        f"\n{'linha':<5} {'arquivo':<38} {'medido':>10} {'predito':>10} "
        f"{'erro':>10} {'risco':<13} status"
    )
    for item in resultados:
        medido = (
            "-"
            if item.distancia_medida_m is None
            else f"{item.distancia_medida_m:.3f}"
        )
        predito = (
            "-"
            if item.distancia_predita_m is None
            else f"{item.distancia_predita_m:.3f}"
        )
        erro = "-" if item.erro_m is None else f"{item.erro_m:+.3f}"
        detalhe = f" ({item.detalhe})" if item.detalhe else ""
        print(
            f"{item.linha:<5} {Path(item.arquivo).name[:38]:<38} "
            f"{medido:>10} {predito:>10} {erro:>10} "
            f"{(item.risco or '-'):<13} {item.status}{detalhe}"
        )

    print("\nResumo:")
    if metricas["n"] == 0:
        print("  Nenhuma medição válida.")
        return
    print(f"  n válidos:                 {metricas['n']}")
    print(f"  erro médio (pred-med):     {metricas['erro_medio_m']:+.3f} m")
    print(f"  erro absoluto médio (MAE): {metricas['mae_m']:.3f} m")
    print(f"  RMSE:                      {metricas['rmse_m']:.3f} m")
    print(f"  erro máximo absoluto:      {metricas['erro_max_abs_m']:.3f} m")
    print(f"  p95 do erro absoluto:      {metricas['p95_erro_abs_m']:.3f} m")
    if metricas["erro_relativo_empirico"] is not None:
        print(
            "  erro relativo empírico:    "
            f"{100 * metricas['erro_relativo_empirico']:.1f}%"
        )
    validos = [r for r in resultados if r.dentro_da_incerteza is not None]
    if validos:
        cobertura = sum(bool(r.dentro_da_incerteza) for r in validos) / len(validos)
        print(f"  cobertura da incerteza:    {100 * cobertura:.1f}%")
    indeterminados = sum(1 for r in resultados if r.status == "indeterminado")
    falhas = sum(1 for r in resultados if r.status == "falha")
    print(f"  indeterminados:            {indeterminados}")
    print(f"  falhas de requisição:      {falhas}")


def _ler_argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Valida a API contra distâncias medidas em campo."
    )
    parser.add_argument("--csv", required=True, type=Path, help="CSV de entrada.")
    parser.add_argument(
        "--api-url",
        default=os.environ.get("API_URL", "http://127.0.0.1:8000"),
        help="Base URL da API.",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("API_KEY"),
        help="X-API-Key (default: variável API_KEY).",
    )
    parser.add_argument(
        "--coluna-arquivo", default="arquivo_imagem", help="Nome da coluna da foto."
    )
    parser.add_argument(
        "--coluna-distancia",
        default="distancia_medida_m",
        help="Nome da coluna da distância medida.",
    )
    parser.add_argument("--delimiter", default=",", help="Delimitador do CSV.")
    parser.add_argument(
        "--focal-length-px",
        type=float,
        default=None,
        help="Focal em pixels para todas as fotos (opcional).",
    )
    parser.add_argument("--device-model", default=None)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument(
        "--saida-json", type=Path, default=None, help="Grava resultados em JSON."
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _ler_argumentos(argv)
    if not args.api_key:
        print("Informe --api-key ou defina API_KEY no ambiente.", file=sys.stderr)
        return 2
    if not args.csv.is_file():
        print(f"CSV não encontrado: {args.csv}", file=sys.stderr)
        return 2

    with args.csv.open(newline="", encoding="utf-8") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=args.delimiter)
        if leitor.fieldnames is None:
            print("CSV sem cabeçalho.", file=sys.stderr)
            return 2
        faltantes = {
            args.coluna_arquivo,
            args.coluna_distancia,
        } - set(leitor.fieldnames)
        if faltantes:
            print(f"Colunas ausentes no CSV: {sorted(faltantes)}", file=sys.stderr)
            return 2

        resultados: list[ResultadoLinha] = []
        with httpx.Client(base_url=args.api_url.rstrip("/"), timeout=args.timeout) as cliente:
            cliente.headers.update({"X-API-Key": args.api_key})
            for numero, linha in enumerate(leitor, start=2):
                try:
                    caminho = Path(linha[args.coluna_arquivo]).expanduser()
                    if not caminho.is_absolute():
                        caminho = args.csv.parent / caminho
                    medido = _numero(linha.get(args.coluna_distancia))
                    resultado = _processar_linha(
                        cliente,
                        numero_linha=numero,
                        caminho=caminho,
                        medido=medido,
                        args=args,
                    )
                except Exception as exc:  # linha malformada não derruba o lote
                    resultado = ResultadoLinha(
                        linha=numero,
                        arquivo=str(linha.get(args.coluna_arquivo, "")),
                        distancia_medida_m=None,
                        distancia_predita_m=None,
                        incerteza_m=None,
                        risco=None,
                        erro_m=None,
                        dentro_da_incerteza=None,
                        status="falha",
                        detalhe=f"{type(exc).__name__}: {exc}",
                    )
                resultados.append(resultado)

    pares = [
        (item.distancia_medida_m, item.distancia_predita_m)
        for item in resultados
        if item.distancia_medida_m is not None
        and item.distancia_predita_m is not None
    ]
    metricas = calcular_metricas(pares)
    _imprimir_resumo(resultados, metricas)

    if args.saida_json:
        saida = {
            "csv": str(args.csv),
            "api_url": args.api_url,
            "metricas": metricas,
            "resultados": [asdict(item) for item in resultados],
        }
        args.saida_json.parent.mkdir(parents=True, exist_ok=True)
        args.saida_json.write_text(
            json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nJSON salvo em {args.saida_json}")

    if metricas["n"] == 0:
        return 1
    if any(item.status == "falha" for item in resultados):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
