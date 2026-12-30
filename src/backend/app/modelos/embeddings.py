"""Embeddings de consultas con la API nativa de Gemini.

Deben coincidir con los de la ingesta (``src/ingesta``): mismo modelo, mismas dimensiones y el formato de texto que Google
documenta para indicar la tarea.
"""

from __future__ import annotations

import math

import httpx

from ..config import Settings
from .referencia import leer_modelo


def normalizar_vector(vector: list[float], dimensiones: int) -> list[float]:
    """Recorta el vector a las dimensiones del índice (Matryoshka) y lo normaliza."""
    if len(vector) < dimensiones:
        raise ValueError(f"El modelo devolvió {len(vector)} dimensiones y el índice usa {dimensiones}")
    recorte = vector[:dimensiones]
    norma = math.sqrt(sum(x * x for x in recorte))
    return [x / norma for x in recorte] if norma else recorte


class EmbeddingsGemini:
    def __init__(self, http: httpx.AsyncClient, url_base: str, clave: str, modelo: str, dimensiones: int) -> None:
        self._http = http
        self._url = f"{url_base}/models/{modelo}:batchEmbedContents"
        self._clave = clave
        self._modelo = f"models/{modelo}"
        self._dimensiones = dimensiones

    @classmethod
    def desde_settings(cls, settings: Settings) -> EmbeddingsGemini:
        ref = leer_modelo(settings.modelo_embeddings)
        if ref is None or ref.proveedor != "gemini":
            raise ValueError("MODELO_EMBEDDINGS debe ser un modelo de Gemini")
        clave = settings.clave("gemini")
        if clave is None:
            raise ValueError("Los embeddings necesitan GEMINI_API_KEY")
        return cls(httpx.AsyncClient(timeout=15.0), settings.base_url("gemini"), clave, ref.modelo, settings.embedding_dimensiones)

    async def consulta(self, texto: str) -> list[float]:
        """Vector de una consulta de búsqueda."""
        solicitud = {
            "model": self._modelo,
            "content": {"parts": [{"text": f"task: search result | query: {texto}"}]},
            "outputDimensionality": self._dimensiones,
        }
        respuesta = await self._http.post(self._url, json={"requests": [solicitud]}, headers={"x-goog-api-key": self._clave})
        respuesta.raise_for_status()
        return normalizar_vector(respuesta.json()["embeddings"][0]["values"], self._dimensiones)

    async def cerrar(self) -> None:
        await self._http.aclose()
