"""Configuración del gateway, leída de variables de entorno (en Azure, de Container Apps y Key Vault)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    entorno: Literal["local", "dev", "staging", "prod"] = "local"
    log_level: str = "INFO"
    applicationinsights_connection_string: str | None = None

    # --- Acceso
    gateway_api_keys: SecretStr  # separadas por comas, para rotarlas sin cortar el servicio
    sal_seudonimos: SecretStr  # la misma de la API: los registros de ambos servicios se pueden cruzar

    # --- PostgreSQL. Sin contraseña se usa un token de Microsoft Entra ID.
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "expediente"
    postgres_user: str = "expediente"
    postgres_password: SecretStr | None = None
    postgres_sslmode: str = "require"
    azure_client_id: str | None = None

    # --- Consultas
    consulta_timeout_ms: int = 8000
    cache_segundos: int = 20
    cache_entradas: int = 512
    max_caracteres_respuesta: int = Field(default=14_000, ge=1000)  # tope por respuesta, para cuidar el contexto del modelo

    @field_validator("gateway_api_keys", "sal_seudonimos")
    @classmethod
    def _con_valor(cls, valor: SecretStr) -> SecretStr:
        if not valor.get_secret_value().strip():
            raise ValueError("no puede estar vacío")
        return valor

    def api_keys(self) -> frozenset[str]:
        return frozenset(clave.strip() for clave in self.gateway_api_keys.get_secret_value().split(",") if clave.strip())


@lru_cache
def get_settings() -> Settings:
    """Configuración única del proceso."""
    return Settings()  # type: ignore[call-arg]  # los secretos llegan por variables de entorno
