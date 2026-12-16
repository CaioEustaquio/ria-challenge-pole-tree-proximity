from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

CAMPOS_OBRIGATORIOS = (
    "API_KEY",
    "YOLO_PESOS",
    "YOLO_CLASSES",
    "DEPTH_CHECKPOINT",
    "RISCO_LIMIAR_ALTO_M",
    "RISCO_LIMIAR_MEDIO_M",
    "ERRO_RELATIVO_PROFUNDIDADE",
)


def base_kwargs(tmp_path: Path) -> dict:
    yolo = tmp_path / "best.pt"
    yolo.write_bytes(b"x")
    depth = tmp_path / "depth.pt"
    depth.write_bytes(b"x")
    return {
        "_env_file": None,
        "api_key": "chave-de-teste-123",
        "yolo_pesos": yolo,
        "yolo_classes": {"pole": "poste", "tree": "vegetacao", "wires": "fio"},
        "depth_checkpoint": depth,
        "risco_limiar_alto_m": 1.0,
        "risco_limiar_medio_m": 2.0,
        "erro_relativo_profundidade": 0.2,
    }


def test_settings_obrigatorias_faltando_falham(monkeypatch: pytest.MonkeyPatch):
    for campo in CAMPOS_OBRIGATORIOS:
        monkeypatch.delenv(campo, raising=False)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    texto = str(exc.value)
    for campo in CAMPOS_OBRIGATORIOS:
        assert campo.lower() in texto.lower()


def test_limiares_invertidos_falham(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["risco_limiar_alto_m"] = 3.0
    kwargs["risco_limiar_medio_m"] = 2.0
    with pytest.raises(ValidationError, match="RISCO_LIMIAR_ALTO_M"):
        Settings(**kwargs)


def test_erro_relativo_fora_da_faixa_falha(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["erro_relativo_profundidade"] = 0
    with pytest.raises(ValidationError, match="ERRO_RELATIVO_PROFUNDIDADE"):
        Settings(**kwargs)


def test_backend_nao_implementado_falha(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["depth_backend"] = "depth_anything_3"
    with pytest.raises(ValidationError, match="não implementado"):
        Settings(**kwargs)


def test_classes_sem_vegetacao_falham(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["yolo_classes"] = {"wires": "fio", "pole": "poste"}
    with pytest.raises(ValidationError, match="vegetacao"):
        Settings(**kwargs)


def test_papel_invalido_falha(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["yolo_classes"] = {"tree": "arvore", "wires": "fio"}
    with pytest.raises(ValidationError, match="Papel"):
        Settings(**kwargs)


def test_api_key_curta_falha(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["api_key"] = "curta"
    with pytest.raises(ValidationError, match="API_KEY"):
        Settings(**kwargs)


def test_janela_dispersao_precisa_ser_maior(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["percentil_distancia"] = 10
    kwargs["percentil_janela_dispersao"] = 5
    with pytest.raises(ValidationError, match="PERCENTIL_JANELA_DISPERSAO"):
        Settings(**kwargs)


def test_propriedades_derivadas(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["max_upload_mb"] = 1.5
    kwargs["cors_origins"] = "https://app.exemplo, https://admin.exemplo"
    kwargs["sensor_widths"] = {"iPhone 15": 9.8}
    settings = Settings(**kwargs)
    assert settings.max_upload_bytes == int(1.5 * 1024 * 1024)
    assert settings.origens_cors == [
        "https://app.exemplo",
        "https://admin.exemplo",
    ]
    assert settings.largura_sensor_mm(" iphone   15 ") == 9.8
    assert settings.largura_sensor_mm("outro") is None


def test_config_publica_nao_expoe_api_key(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["api_key_admin"] = "chave-admin-123"
    settings = Settings(**kwargs)
    dados = settings.como_dict_publico()
    assert "api_key" not in dados
    assert "api_key_admin" not in dados
    assert dados["api_key_definida"] is True
    assert dados["api_key_admin_definida"] is True


def test_api_key_admin_vazia_vira_none_e_curta_falha(tmp_path: Path):
    kwargs = base_kwargs(tmp_path)
    kwargs["api_key_admin"] = "   "
    assert Settings(**kwargs).api_key_admin is None

    kwargs["api_key_admin"] = "curta"
    with pytest.raises(ValidationError, match="API_KEY_ADMIN"):
        Settings(**kwargs)
