"""Implementação do estimador de profundidade métrica Apple Depth Pro."""

from __future__ import annotations

import contextlib
import logging
import math
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.erros import ErroConfiguracao, ErroInferencia
from app.services.profundidade.base import (
    EstimadorProfundidade,
    ResultadoProfundidade,
)
from app.utils.device import InfoDispositivo, sincronizar

LOGGER = logging.getLogger(__name__)


@contextlib.contextmanager
def _torch_load_confiavel() -> Iterator[None]:
    """Compatibilidade com torch>=2.6, cujo default passou a weights_only=True.

    O checkpoint é local e informado pelo operador; ainda assim, limitamos o
    patch ao carregamento do modelo e restauramos a função em seguida.
    """
    import torch

    original = torch.load

    def carregar(*args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("weights_only", False)
        return original(*args, **kwargs)

    torch.load = carregar  # type: ignore[assignment]
    try:
        yield
    finally:
        torch.load = original  # type: ignore[assignment]


class EstimadorDepthPro(EstimadorProfundidade):
    nome = "depth_pro"

    def __init__(
        self,
        *,
        checkpoint: Path,
        device: InfoDispositivo,
        fp16: bool,
        permitir_fallback_cpu: bool,
    ) -> None:
        self._checkpoint = Path(checkpoint)
        self._device_original = device
        self._dispositivo_atual = device.tipo
        self._usar_fp16 = bool(fp16 and device.fp16_disponivel)
        self._permitir_fallback_cpu = permitir_fallback_cpu
        self._model = None
        self._precision: Any = None
        self._avisos_carregamento: list[str] = []

    @property
    def dispositivo(self) -> str:
        return self._dispositivo_atual

    def info(self) -> dict[str, Any]:
        return {
            "modelo": self.nome,
            "checkpoint": str(self._checkpoint),
            "dispositivo": self._dispositivo_atual,
            "fp16": self._usar_fp16,
        }

    def _criar_modelo(self) -> None:
        import torch
        from depth_pro.depth_pro import (
            DEFAULT_MONODEPTH_CONFIG_DICT,
            create_model_and_transforms,
        )

        if not self._checkpoint.is_file():
            raise ErroConfiguracao(
                f"DEPTH_CHECKPOINT não encontrado: {self._checkpoint}. "
                "Baixe o checkpoint oficial do Depth Pro."
            )

        precisao = torch.float16 if self._usar_fp16 else torch.float32
        config = replace(
            DEFAULT_MONODEPTH_CONFIG_DICT,
            checkpoint_uri=str(self._checkpoint),
        )
        try:
            with _torch_load_confiavel():
                self._model, _ = create_model_and_transforms(
                    config=config,
                    device=torch.device(self._dispositivo_atual),
                    precision=precisao,
                )
            self._precision = precisao
        except (RuntimeError, NotImplementedError) as exc:
            if self._dispositivo_atual == "mps" and self._permitir_fallback_cpu:
                LOGGER.warning(
                    "falha ao carregar Depth Pro em MPS; tentando CPU",
                    extra={
                        "evento": "fallback_cpu_carregamento",
                        "detalhe": type(exc).__name__,
                    },
                )
                self._dispositivo_atual = "cpu"
                self._usar_fp16 = False
                self._avisos_carregamento.append("fallback_cpu_mps")
                with _torch_load_confiavel():
                    self._model, _ = create_model_and_transforms(
                        config=config,
                        device=torch.device("cpu"),
                        precision=torch.float32,
                    )
                self._precision = torch.float32
            else:
                raise

        if self._model is None:
            raise ErroConfiguracao("Não foi possível carregar o Depth Pro.")
        self._model.eval()
        LOGGER.info(
            "modelo de profundidade carregado",
            extra={
                "evento": "depth_pro_carregado",
                "dispositivo": self._dispositivo_atual,
                "modelo_profundidade": self.nome,
            },
        )

    def carregar(self) -> None:
        try:
            self._criar_modelo()
        except ErroConfiguracao:
            raise
        except Exception as exc:  # pragma: no cover - falha de ambiente/modelo
            raise ErroConfiguracao(
                "Falha ao carregar o Depth Pro. Verifique DEPTH_CHECKPOINT, "
                "a instalação de torch/torchvision e a licença dos pesos. "
                f"Detalhe: {type(exc).__name__}: {exc}"
            ) from exc

    def _mover_para_cpu(self) -> None:
        import torch

        if self._model is not None:
            self._model.to("cpu")
            self._model.float()
        self._dispositivo_atual = "cpu"
        self._precision = torch.float32
        self._usar_fp16 = False
        if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
            with contextlib.suppress(Exception):
                torch.mps.empty_cache()

    def _preparar_tensor(self, rgb: np.ndarray):
        import torch

        # PIL entrega arrays somente-leitura; torch.from_numpy exige memória
        # gravável, então garantimos uma cópia contígua.
        array = np.array(rgb, dtype=np.uint8, copy=True, order="C")
        tensor = torch.from_numpy(array).permute(2, 0, 1)
        tensor = tensor.to(dtype=torch.float32).div_(255.0)
        tensor = (tensor - 0.5) / 0.5
        return tensor.to(
            device=self._dispositivo_atual,
            dtype=self._precision,
        )

    def _inferir(self, tensor, focal_px: float | None):
        import torch

        entrada = tensor.unsqueeze(0) if tensor.ndim == 3 else tensor
        # O Depth Pro chama ``f_px.squeeze()`` internamente; por isso a focal
        # precisa ser um tensor (float puro não tem o método).
        f_px = None
        if focal_px is not None:
            f_px = torch.tensor(
                float(focal_px),
                device=entrada.device,
                dtype=entrada.dtype,
            )
        with torch.inference_mode():
            previsao = self._model.infer(entrada, f_px=f_px)
        sincronizar(
            InfoDispositivo(
                tipo=self._dispositivo_atual,
                descricao="",
                fp16_disponivel=self._usar_fp16,
            )
        )
        return previsao

    def estimar(
        self, rgb: np.ndarray, focal_px: float | None
    ) -> ResultadoProfundidade:
        if self._model is None:
            raise ErroInferencia("Depth Pro não foi carregado.")
        if rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ErroInferencia("Imagem de entrada do Depth Pro deve ser RGB HxWx3.")

        tensor = self._preparar_tensor(rgb)
        avisos = list(self._avisos_carregamento)
        try:
            previsao = self._inferir(tensor, focal_px)
        except (RuntimeError, NotImplementedError) as exc:
            if self._dispositivo_atual == "mps" and self._permitir_fallback_cpu:
                LOGGER.warning(
                    "inferência Depth Pro falhou em MPS; repetindo em CPU",
                    extra={
                        "evento": "fallback_cpu_inferencia",
                        "detalhe": f"{type(exc).__name__}: {exc}",
                    },
                )
                self._mover_para_cpu()
                avisos.append("fallback_cpu_mps")
                tensor = self._preparar_tensor(rgb)
                previsao = self._inferir(tensor, focal_px)
            elif (
                self._usar_fp16
                and self._dispositivo_atual.startswith("cuda")
            ):
                LOGGER.warning(
                    "inferência FP16 falhou em CUDA; repetindo em FP32",
                    extra={
                        "evento": "fallback_fp32",
                        "detalhe": f"{type(exc).__name__}: {exc}",
                    },
                )
                import torch

                if self._model is not None:
                    self._model.float()
                self._usar_fp16 = False
                self._precision = torch.float32
                avisos.append("fp16_desativado")
                tensor = self._preparar_tensor(rgb)
                previsao = self._inferir(tensor, focal_px)
            else:
                raise

        profundidade = previsao["depth"].detach().float().cpu().numpy()
        profundidade = np.squeeze(profundidade).astype(np.float32)
        if profundidade.shape != rgb.shape[:2]:
            profundidade = cv2.resize(
                profundidade,
                (rgb.shape[1], rgb.shape[0]),
                interpolation=cv2.INTER_LINEAR,
            )
        validos = np.isfinite(profundidade) & (profundidade > 0)
        if not np.any(validos):
            raise ErroInferencia("Depth Pro não retornou pixels de profundidade válidos.")

        focal_estimada = False
        focal_tensor = previsao.get("focallength_px")
        focal_saida: float | None = focal_px
        if focal_px is None:
            focal_estimada = True
            try:
                focal_saida = float(
                    focal_tensor.detach().float().cpu().item()  # type: ignore[union-attr]
                )
            except Exception:
                focal_saida = None
            if focal_saida is None or not math.isfinite(focal_saida) or focal_saida <= 0:
                focal_saida = None
                avisos.append("focal_estimada_invalida")
        elif focal_saida is not None:
            focal_estimada = False

        return ResultadoProfundidade(
            profundidade_m=profundidade,
            focal_px=focal_saida,
            focal_estimada=focal_estimada,
            metrica=True,
            dispositivo=self._dispositivo_atual,
            avisos=list(dict.fromkeys(avisos)),
        )
