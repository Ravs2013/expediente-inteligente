"""Configuración del backend, leída de variables de entorno (en Azure, de Container Apps y Key Vault).

Los nombres de Azure y de terceros se conservan tal como los documenta cada proveedor (``AZURE_SEARCH_ENDPOINT``,
``GEMINI_API_KEY``); los parámetros propios están en español. Los modelos se escriben como ``proveedor:modelo``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

CLAVE_VACIA = "sin-configurar"
"""Valor que Key Vault guarda cuando no se entregó la clave de un proveedor: equivale a no tener clave."""

Proveedor = Literal["gemini", "groq"]


class ConfiguracionInvalida(RuntimeError):
    """Falta un valor obligatorio o no es válido: el proceso no debe arrancar."""


class Settings(BaseSettings):
    """Parámetros de la API, el procesador y las tareas programadas."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    entorno: Literal["local", "dev", "staging", "prod"] = "local"
    log_level: str = "INFO"

    # --- Acceso de usuarios
    jwt_signing_key: SecretStr | None = None  # HS256, 32 caracteres como mínimo
    jwt_horas: int = Field(default=8, ge=1, le=24)
    sal_seudonimos: SecretStr | None = None  # los registros guardan un seudónimo del usuario, nunca su identificador
    supervisor_inicial: str = "supervisor"  # cuenta que se crea si la base no tiene usuarios
    supervisor_inicial_clave: SecretStr | None = None

    # --- Proveedores de modelos
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # --- Modelos por función. Si el principal falla o no tiene clave, responde el respaldo.
    modelo_chat: str = "gemini:gemini-3.5-flash-lite"  # síntesis y agente de datos
    modelo_chat_respaldo: str = "groq:openai/gpt-oss-120b"
    modelo_rapido: str = "groq:openai/gpt-oss-20b"  # router, calificador, reescritura y juez
    modelo_rapido_respaldo: str = "gemini:gemini-3.5-flash-lite"
    modelo_extraccion: str = "gemini:gemini-3.5-flash-lite"  # clasificación y extracción de documentos
    modelo_extraccion_respaldo: str = "groq:openai/gpt-oss-120b"
    modelo_vision_respaldo: str = ""  # respaldo para PDF escaneados; vacío: el escaneo queda en error
    modelo_embeddings: str = "gemini:gemini-embedding-2"  # debe coincidir con el de la ingesta
    modelo_guardia: str = "groq:meta-llama/llama-prompt-guard-2-86m"  # vacío: solo el detector local
    modelo_juez: str = ""  # evaluación en línea; vacío: el modelo rápido con su respaldo
    embedding_dimensiones: int = 1536
    esfuerzo_chat: Literal["minimal", "low", "medium", "high"] = "low"
    esfuerzo_rapido: Literal["minimal", "low", "medium", "high"] = "minimal"
    max_tokens_respuesta: int = 4000

    # --- Resiliencia de los proveedores (app.modelos.resiliencia)
    llm_timeout_s: float = 30.0  # por intento
    llm_intentos_maximos: int = Field(default=3, ge=1, le=5)
    llm_espera_inicial_s: float = 1.0
    llm_espera_maxima_s: float = 12.0  # también es el Retry-After máximo que se respeta
    circuito_umbral_fallos: int = 5
    circuito_enfriamiento_s: float = 120.0
    salida_reparaciones: int = 1  # correcciones que se piden al modelo si su salida no cumple el esquema

    # --- Prompts y contexto
    prompt_versiones: Annotated[dict[str, int], NoDecode] = Field(default_factory=dict)  # "router=2,sintesis=1"
    sintesis_max_tokens: int = 6000  # presupuesto de fuentes por respuesta
    sintesis_max_tokens_fuente: int = 1500
    juez_max_tokens: int = 5000
    juez_max_tokens_fuente: int = 1000
    verificar_fundamentacion: bool = True

    # --- Recuperación (Azure AI Search)
    azure_search_endpoint: str = ""  # vacío: el asistente responde sin base de conocimiento
    azure_search_index: str = "conocimiento-consumo"
    recuperacion_candidatos: int = 40
    recuperacion_finales: int = 6
    recuperacion_puntaje_minimo: float = 1.5  # escala de 0 a 4 del semantic ranker

    # --- Asistente
    max_caracteres_pregunta: int = 2000
    guardia_umbral: float = 0.5  # probabilidad de ataque desde la que se bloquea
    agente_max_llamadas_modelo: int = 6
    agente_max_herramientas: int = 8
    preguntas_por_minuto: int = 20
    retencion_dias: int = 90
    evaluacion_muestra: float = Field(default=0.1, ge=0, le=1)
    evaluacion_lote: int = 20

    # --- Gateway MCP
    mcp_gateway_url: str = "http://localhost:8080/mcp"
    mcp_gateway_api_key: SecretStr | None = None

    # --- PostgreSQL. Sin contraseña se usa un token de Microsoft Entra ID.
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "expediente"
    postgres_user: str = "expediente"
    postgres_password: SecretStr | None = None
    postgres_sslmode: str = "require"
    # Identidades que reciben un rol de mínimo privilegio, como "nombre|object-id"
    pg_rol_procesador: str | None = None
    pg_rol_gateway: str | None = None
    pg_lectores_bi: str | None = None  # usuarios de Entra con lectura del esquema bi, separados por comas

    # --- Documentos y cola de trabajo (Azure Storage)
    azure_storage_account_name: str | None = None  # identidad administrada
    azure_storage_connection_string: SecretStr | None = None  # solo desarrollo, con Azurite
    azure_client_id: str | None = None
    contenedor_expedientes: str = "expedientes"
    cola_expedientes: str = "expedientes-entrantes"
    max_mb_por_documento: int = 15
    max_documentos_por_expediente: int = 8
    max_paginas_por_documento: int = 40
    extraccion_timeout_s: float = 20.0  # por intento

    # --- Procesador de la cola
    procesador_concurrencia: int = Field(default=2, ge=1)
    procesador_visibilidad_s: int = 300  # tiempo que un mensaje queda oculto mientras se procesa
    procesador_max_entregas: int = 3
    procesador_espera_vacia_s: float = 2.0

    # --- HTTP
    cors_origins: list[str] = Field(default_factory=list)
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "public"

    # --- Observabilidad
    applicationinsights_connection_string: str | None = None
    trazar_contenido: bool = False  # guarda prompts y respuestas en las trazas; nunca en producción

    @field_validator("prompt_versiones", mode="before")
    @classmethod
    def _leer_versiones(cls, valor: Any) -> Any:
        """Acepta un diccionario, un JSON o pares ``nombre=versión`` separados por comas."""
        if not isinstance(valor, str):
            return valor
        texto = valor.strip()
        if not texto:
            return {}
        if texto.startswith("{"):
            return json.loads(texto)
        pares = (parte.split("=", 1) for parte in texto.split(",") if parte.strip())
        return {nombre.strip(): int(version) for nombre, version in pares}

    @property
    def es_produccion(self) -> bool:
        return self.entorno == "prod"

    def clave(self, proveedor: str) -> str | None:
        """Clave de API del proveedor, o ``None`` si no está configurada."""
        valor: SecretStr | None = getattr(self, f"{proveedor}_api_key", None)
        texto = valor.get_secret_value().strip() if valor is not None else ""
        return texto if texto and texto != CLAVE_VACIA else None

    def base_url(self, proveedor: str) -> str:
        """URL base de la API del proveedor, sin barra final."""
        url: str = getattr(self, f"{proveedor}_base_url")
        return url.rstrip("/")

    def secreto(self, nombre: str, *, minimo: int = 1) -> str:
        """Valor de un secreto obligatorio. Lanza ``ConfiguracionInvalida`` si falta o es demasiado corto."""
        valor: SecretStr | None = getattr(self, nombre)
        texto = valor.get_secret_value() if valor is not None else ""
        if len(texto) < minimo:
            raise ConfiguracionInvalida(f"{nombre.upper()} no está configurado o tiene menos de {minimo} caracteres")
        return texto


@lru_cache
def get_settings() -> Settings:
    """Configuración única del proceso."""
    return Settings()
