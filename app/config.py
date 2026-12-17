"""Configurações da API, carregadas exclusivamente de variáveis de ambiente/.env."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PAPEIS_VALIDOS = {"vegetacao", "fio", "poste"}
PAPEIS_OBRIGATORIOS = {"vegetacao", "fio"}


class Settings(BaseSettings):
    """Configuração tipada da aplicação.

    Os valores marcados como obrigatórios no documento de especificação
    (limiares de risco, erro de profundidade, pesos e API key) não possuem
    default: a aplicação falha no startup se não forem informados.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Aplicação
    ambiente: str = "dev"
    log_level: str = "INFO"
    log_json: bool = True

    # Segurança / HTTP
    api_key: SecretStr
    api_key_admin: SecretStr | None = None
    cors_origins: str = ""
    max_upload_mb: float = 20.0

    # Ocorrências: banco, imagens e sessões
    database_url: str = "file:./data/database.db"
    uploads_dir: Path = Path("data/uploads")
    sessao_horas: float = 12.0
    # False sobe a aplicação sem carregar os modelos; as análises ficam PENDING.
    analise_habilitada: bool = True
    # Ligue somente após validar as distâncias com medições de campo.
    distancia_validada: bool = False

    # Imagem
    max_image_side: int = 1280
    simplificar_epsilon_rel: float = 0.002
    min_area_poligono_rel: float = 0.00005
    max_pontos_poligono: int = 500
    max_deteccoes_por_papel: int = 50
    sensor_widths: dict[str, float] = Field(default_factory=dict)

    # Segmentação
    yolo_pesos: Path
    yolo_classes: dict[str, str]
    yolo_conf: float = 0.25
    yolo_imgsz: int = 1280

    # Profundidade
    depth_backend: str = "depth_pro"
    depth_checkpoint: Path
    depth_fp16: bool = True
    depth_permitir_fallback_cpu: bool = True

    # Geometria
    device: Literal["auto", "cuda", "mps", "cpu"] = "auto"
    percentil_distancia: float = 2.0
    percentil_janela_dispersao: float = 10.0
    min_pontos_geometria: int = 5
    max_pontos_por_papel: int = 20_000
    profundidade_min_m: float = 0.05
    profundidade_max_m: float = 200.0
    raio_mediana_fio_px: int = 15
    estrategia_profundidade_fio: Literal["mediana_vizinhanca", "direta"] = (
        "mediana_vizinhanca"
    )

    # Risco (TODO(usuário) no documento: sem valores default)
    risco_limiar_alto_m: float
    risco_limiar_medio_m: float
    erro_relativo_profundidade: float

    # Confiança (heurística de detecção, não probabilidade calibrada)
    confianca_penalidade_focal_estimada: float = 0.7

    # Persistência opcional (LGPD: desligada por padrão)
    salvar_imagens: bool = False
    dir_imagens: Path = Path("dados/imagens")

    @field_validator("database_url")
    @classmethod
    def validar_database_url(cls, valor: str) -> str:
        if not valor.startswith("file:") or not valor.removeprefix("file:").strip():
            raise ValueError(
                "DATABASE_URL deve ter o formato file:<caminho>, "
                "por exemplo file:./data/database.db."
            )
        return valor

    @field_validator("sessao_horas")
    @classmethod
    def validar_sessao_horas(cls, valor: float) -> float:
        if valor <= 0:
            raise ValueError("SESSAO_HORAS deve ser maior que zero.")
        return valor

    @field_validator("depth_backend")
    @classmethod
    def validar_backend_profundidade(cls, valor: str) -> str:
        if valor != "depth_pro":
            raise ValueError(
                f"DEPTH_BACKEND={valor!r} não implementado. "
                "Backends disponíveis nesta versão: 'depth_pro'."
            )
        return valor

    @field_validator("yolo_classes")
    @classmethod
    def validar_classes_yolo(cls, valor: dict[str, str]) -> dict[str, str]:
        if not valor:
            raise ValueError("YOLO_CLASSES não pode ser vazio.")
        normalizado: dict[str, str] = {}
        for classe, papel in valor.items():
            classe_limpa = str(classe).strip()
            papel_limpo = str(papel).strip().lower()
            if not classe_limpa:
                raise ValueError("YOLO_CLASSES contém nome de classe vazio.")
            if papel_limpo not in PAPEIS_VALIDOS:
                raise ValueError(
                    f"Papel {papel!r} inválido para a classe {classe!r}. "
                    f"Use um de {sorted(PAPEIS_VALIDOS)}."
                )
            normalizado[classe_limpa] = papel_limpo
        papeis = set(normalizado.values())
        faltantes = PAPEIS_OBRIGATORIOS - papeis
        if faltantes:
            raise ValueError(
                "YOLO_CLASSES precisa mapear ao menos uma classe para cada papel "
                f"obrigatório: {sorted(faltantes)}."
            )
        return normalizado

    @field_validator("sensor_widths")
    @classmethod
    def validar_sensor_widths(cls, valor: dict[str, float]) -> dict[str, float]:
        for chave, largura in valor.items():
            if not str(chave).strip():
                raise ValueError("SENSOR_WIDTHS contém chave vazia.")
            if largura <= 0 or largura > 100:
                raise ValueError(
                    f"SENSOR_WIDTHS[{chave!r}] deve estar entre 0 e 100 mm."
                )
        return valor

    @field_validator("api_key")
    @classmethod
    def validar_api_key(cls, valor: SecretStr) -> SecretStr:
        if len(valor.get_secret_value()) < 8:
            raise ValueError("API_KEY deve ter ao menos 8 caracteres.")
        return valor

    @field_validator("api_key_admin", mode="before")
    @classmethod
    def normalizar_api_key_admin(cls, valor: Any) -> Any:
        if valor is None:
            return None
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    @field_validator("api_key_admin")
    @classmethod
    def validar_api_key_admin(cls, valor: SecretStr | None) -> SecretStr | None:
        if valor is None:
            return None
        if len(valor.get_secret_value()) < 8:
            raise ValueError("API_KEY_ADMIN deve ter ao menos 8 caracteres.")
        return valor

    @field_validator("max_image_side")
    @classmethod
    def validar_lado_maximo(cls, valor: int) -> int:
        if valor < 64:
            raise ValueError("MAX_IMAGE_SIDE deve ser >= 64.")
        return valor

    @field_validator("max_upload_mb")
    @classmethod
    def validar_tamanho_upload(cls, valor: float) -> float:
        if valor <= 0:
            raise ValueError("MAX_UPLOAD_MB deve ser maior que zero.")
        return valor

    @field_validator("raio_mediana_fio_px")
    @classmethod
    def validar_raio_fio(cls, valor: int) -> int:
        if valor < 1:
            raise ValueError("RAIO_MEDIANA_FIO_PX deve ser >= 1.")
        return valor

    @field_validator("percentil_distancia")
    @classmethod
    def validar_percentil(cls, valor: float) -> float:
        if not 0 <= valor <= 100:
            raise ValueError("PERCENTIL_DISTANCIA deve estar entre 0 e 100.")
        return valor

    @field_validator("percentil_janela_dispersao")
    @classmethod
    def validar_percentil_janela(cls, valor: float) -> float:
        if not 0 < valor <= 100:
            raise ValueError("PERCENTIL_JANELA_DISPERSAO deve estar entre 0 e 100.")
        return valor

    @field_validator("simplificar_epsilon_rel")
    @classmethod
    def validar_epsilon(cls, valor: float) -> float:
        if valor <= 0:
            raise ValueError("SIMPLIFICAR_EPSILON_REL deve ser maior que zero.")
        return valor

    @field_validator("min_area_poligono_rel")
    @classmethod
    def validar_area_minima(cls, valor: float) -> float:
        if valor < 0:
            raise ValueError("MIN_AREA_POLIGONO_REL não pode ser negativo.")
        return valor

    @field_validator("min_pontos_geometria", "max_pontos_por_papel")
    @classmethod
    def validar_contagens(cls, valor: int) -> int:
        if valor < 2:
            raise ValueError("Contagens de pontos devem ser >= 2.")
        return valor

    @model_validator(mode="after")
    def validar_invariantes(self) -> Settings:
        if not 0 < self.risco_limiar_alto_m < self.risco_limiar_medio_m:
            raise ValueError(
                "É necessário 0 < RISCO_LIMIAR_ALTO_M < RISCO_LIMIAR_MEDIO_M."
            )
        if not 0 < self.erro_relativo_profundidade <= 1:
            raise ValueError(
                "ERRO_RELATIVO_PROFUNDIDADE deve estar no intervalo (0, 1]. "
                "Calibre com medições de campo."
            )
        if self.profundidade_min_m <= 0:
            raise ValueError("PROFUNDIDADE_MIN_M deve ser maior que zero.")
        if self.profundidade_max_m <= self.profundidade_min_m:
            raise ValueError(
                "PROFUNDIDADE_MAX_M deve ser maior que PROFUNDIDADE_MIN_M."
            )
        if self.percentil_janela_dispersao <= self.percentil_distancia:
            raise ValueError(
                "PERCENTIL_JANELA_DISPERSAO deve ser maior que PERCENTIL_DISTANCIA."
            )
        if not 0 < self.confianca_penalidade_focal_estimada <= 1:
            raise ValueError(
                "CONFIANCA_PENALIDADE_FOCAL_ESTIMADA deve estar em (0, 1]."
            )
        return self

    @property
    def origens_cors(self) -> list[str]:
        return [origem.strip() for origem in self.cors_origins.split(",") if origem.strip()]

    @property
    def caminho_banco(self) -> Path:
        return Path(self.database_url.removeprefix("file:").strip())

    @property
    def cookie_seguro(self) -> bool:
        """Fora de desenvolvimento o cookie de sessão só trafega em HTTPS."""
        return self.ambiente.strip().lower() not in {"dev", "teste"}

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    def largura_sensor_mm(self, device_model: str | None) -> float | None:
        """Consulta tolerante da tabela opcional de largura de sensor."""
        if not device_model or not self.sensor_widths:
            return None
        alvo = " ".join(device_model.lower().split())
        for chave, largura in self.sensor_widths.items():
            if " ".join(str(chave).lower().split()) == alvo:
                return float(largura)
        return None

    def como_dict_publico(self) -> dict[str, Any]:
        """Configuração segura para log (nunca inclui a API key)."""
        dados = self.model_dump(
            exclude={"api_key", "api_key_admin", "sensor_widths"},
            mode="json",
        )
        dados["api_key_definida"] = True
        dados["api_key_admin_definida"] = self.api_key_admin is not None
        return dados
