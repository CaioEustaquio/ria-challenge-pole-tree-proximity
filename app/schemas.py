"""Modelos Pydantic do contrato HTTP."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ClasseRisco = Literal["baixo", "medio", "alto", "indeterminado"]
OrigemFocal = Literal["app", "exif", "estimada_pelo_modelo", "indisponivel"]


class Deteccao(BaseModel):
    poligono: list[list[float]] = Field(
        description="Polígono simplificado em pixels da imagem original."
    )
    score: float = Field(ge=0.0, le=1.0)


class Deteccoes(BaseModel):
    vegetacao: list[Deteccao] = Field(default_factory=list)
    fio: list[Deteccao] = Field(default_factory=list)
    poste: list[Deteccao] = Field(default_factory=list)


class ImagemInfo(BaseModel):
    largura: int = Field(ge=1)
    altura: int = Field(ge=1)


class ImagemProfundidade(BaseModel):
    data_url: str = Field(
        description="Imagem PNG em base64 (data URL) do mapa de profundidade."
    )
    largura: int = Field(ge=1)
    altura: int = Field(ge=1)
    profundidade_min_m: float
    profundidade_max_m: float
    escala: Literal["inversa_turbo"] = "inversa_turbo"


class TemposMs(BaseModel):
    segmentacao: int = Field(ge=0)
    profundidade: int = Field(ge=0)
    geometria: int = Field(ge=0)
    total: int = Field(ge=0)


class RespostaAnalise(BaseModel):
    id_analise: str
    risco: ClasseRisco
    distancia_min_m: float | None
    incerteza_m: float | None
    confianca: float = Field(ge=0.0, le=1.0)
    deteccoes: Deteccoes
    imagem: ImagemInfo
    focal_origem: OrigemFocal
    modelo_profundidade: str
    dispositivo: str
    tempo_ms: TemposMs
    avisos: list[str] = Field(default_factory=list)
    aviso_seguranca: str
    imagem_profundidade: ImagemProfundidade | None = None


class RespostaPerfil(BaseModel):
    perfil: Literal["padrao", "adm"]
    eh_adm: bool


class RespostaErro(BaseModel):
    erro: str
    mensagem: str


class RespostaHealth(BaseModel):
    status: str
    device: str
    depth_model: str
