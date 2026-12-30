"""Configuración de la ingesta, leída de variables de entorno (en Azure, de Container Apps y Key Vault)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    log_level: str = "INFO"

    # --- Índice
    azure_search_endpoint: str
    azure_search_index: str = "conocimiento-consumo"
    azure_client_id: str | None = None

    # --- Vectores. El modelo y las dimensiones deben coincidir con los de la API, que vectoriza las consultas.
    gemini_api_key: SecretStr
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    modelo_embeddings: str = "gemini:gemini-embedding-2"
    embedding_dimensiones: int = 1536
    embedding_lote: int = Field(default=8, ge=1, le=100)

    # --- Fuentes
    carpeta_conocimiento: Path = Path(__file__).resolve().parents[1] / "conocimiento"
    azure_storage_account_name: str | None = None  # vacío: solo la carpeta incluida en la imagen
    contenedor_conocimiento: str = "conocimiento"

    # --- Fragmentos, en caracteres (cerca de 4 por token)
    fragmento_caracteres: int = 2800
    fragmento_solape: int = 400

    @property
    def nombre_modelo(self) -> str:
        """Nombre del modelo sin el proveedor: ``gemini:gemini-embedding-2`` es ``gemini-embedding-2``."""
        proveedor, _, modelo = self.modelo_embeddings.partition(":")
        if proveedor != "gemini" or not modelo:
            raise ValueError(f"MODELO_EMBEDDINGS debe tener la forma gemini:<modelo>, no {self.modelo_embeddings!r}")
        return modelo


@lru_cache
def get_settings() -> Settings:
    """Configuración única del proceso."""
    return Settings()  # type: ignore[call-arg]  # los valores obligatorios llegan por variables de entorno
