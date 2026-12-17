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


# --- Usuários e ocorrências -------------------------------------------------
# Os nomes dos campos seguem as colunas do banco.

PerfilAcesso = Literal["ADMIN", "OPERATOR", "USER"]
StatusOcorrencia = Literal["OPEN", "IN_ANALYSIS", "IN_PROGRESS", "RESOLVED", "CLOSED"]
StatusAnalise = Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
NivelRisco = Literal["LOW", "MEDIUM", "HIGH", "UNDETERMINED"]
StatusProximidade = Literal["NEAR", "MODERATE", "FAR", "UNDETERMINED"]


class CredenciaisLogin(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=200)


class NovoUsuario(BaseModel):
    name: str
    username: str
    password: str
    role: PerfilAcesso


class UsuarioResposta(BaseModel):
    id: int
    name: str
    username: str
    role: PerfilAcesso
    created_at: str
    updated_at: str


class DeteccoesOcorrencia(Deteccoes):
    imagem: ImagemInfo


class AnaliseOcorrencia(BaseModel):
    analysis_status: StatusAnalise
    risk_level: NivelRisco | None
    tree_detected: bool | None
    pole_detected: bool | None
    wires_detected: bool | None
    proximity_status: StatusProximidade | None
    estimated_distance_meters: float | None = Field(
        description="Nulo enquanto DISTANCIA_VALIDADA=false ou sem estimativa."
    )
    depth_image_url: str | None
    detections: DeteccoesOcorrencia | None = Field(
        description="Contornos da segmentação; omitidos na listagem."
    )
    created_at: str
    updated_at: str


class OcorrenciaResposta(BaseModel):
    id: int
    user_id: int
    username: str
    description: str
    latitude: float
    longitude: float
    location_accuracy: float | None
    location_captured_at: str | None
    status: StatusOcorrencia
    created_at: str
    updated_at: str
    image_url: str
    thumbnail_url: str
    analysis: AnaliseOcorrencia


class AlterarStatus(BaseModel):
    status: StatusOcorrencia
