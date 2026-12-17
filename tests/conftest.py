"""Fixtures compartilhadas."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.fabrica import criar_app
from tests.fakes import FakeEstimador, FakeSegmentador
from tests.utilitarios import imagem_jpeg


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    yolo = tmp_path / "best.pt"
    yolo.write_bytes(b"pesos-falsos")
    depth = tmp_path / "depth_pro.pt"
    depth.write_bytes(b"checkpoint-falso")
    return Settings(
        _env_file=None,
        ambiente="teste",
        log_level="WARNING",
        log_json=False,
        api_key="chave-de-teste-123",
        max_upload_mb=2.0,
        max_image_side=1280,
        yolo_pesos=yolo,
        yolo_classes={
            "pole": "poste",
            "tree": "vegetacao",
            "wires": "fio",
        },
        depth_checkpoint=depth,
        device="cpu",
        risco_limiar_alto_m=1.0,
        risco_limiar_medio_m=2.0,
        erro_relativo_profundidade=0.02,
        salvar_imagens=False,
        database_url=f"file:{tmp_path / 'dados' / 'teste.db'}",
        uploads_dir=tmp_path / "uploads",
    )


@pytest.fixture
def foto() -> bytes:
    return imagem_jpeg(1600, 1200)


@pytest.fixture
def client(settings: Settings):
    app = criar_app(
        settings,
        segmentador=FakeSegmentador(),
        estimador=FakeEstimador(),
    )
    with TestClient(app) as cliente:
        yield cliente


@pytest.fixture
def headers() -> dict[str, str]:
    return {"X-API-Key": "chave-de-teste-123"}
