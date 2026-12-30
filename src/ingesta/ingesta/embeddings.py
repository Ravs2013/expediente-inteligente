"""Vectores de los fragmentos con Gemini (``batchEmbedContents``).

Usa el mismo modelo, formato y dimensiones que la API al vectorizar las consultas (``app/modelos/embeddings.py``).
"""

from __future__ import annotations

import math

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

ESTADOS_TRANSITORIOS = frozenset({408, 429, 500, 502, 503, 504})


class ErrorTransitorio(RuntimeError):
    """Límite por minuto, error del servidor o de red: conviene reintentar."""


class Embeddings:
    def __init__(self, http: httpx.AsyncClient, url: str, clave: str, modelo: str, dimensiones: int) -> None:
        self._http = http
        self._url = f"{url.rstrip('/')}/models/{modelo}:batchEmbedContents"
        self._cabeceras = {"x-goog-api-key": clave}
        self._modelo = f"models/{modelo}"
        self._dimensiones = dimensiones

    @retry(retry=retry_if_exception_type(ErrorTransitorio), stop=stop_after_attempt(6), wait=wait_exponential(min=5, max=60), reraise=True)
    async def documentos(self, titulo: str, textos: list[str]) -> list[list[float]]:
        """Un vector normalizado por texto. La cuota gratuita es por minuto: las esperas crecen hasta 60 s."""
        solicitudes = [
            {"model": self._modelo, "content": {"parts": [{"text": f"title: {titulo} | text: {t}"}]}, "outputDimensionality": self._dimensiones} for t in textos
        ]
        try:
            respuesta = await self._http.post(self._url, json={"requests": solicitudes}, headers=self._cabeceras)
        except httpx.TransportError as exc:
            raise ErrorTransitorio(f"Gemini no respondió: {type(exc).__name__}") from exc
        if respuesta.status_code in ESTADOS_TRANSITORIOS:
            raise ErrorTransitorio(f"Gemini respondió {respuesta.status_code}")
        respuesta.raise_for_status()
        vectores = [e["values"] for e in respuesta.json()["embeddings"]]
        if len(vectores) != len(textos):
            raise ValueError(f"Gemini devolvió {len(vectores)} vectores para {len(textos)} textos")
        return [normalizar(v, self._dimensiones) for v in vectores]


def normalizar(vector: list[float], dimensiones: int) -> list[float]:
    """Recorta a las dimensiones del índice (representaciones Matryoshka) y deja norma 1."""
    if len(vector) < dimensiones:
        raise ValueError(f"El modelo devolvió {len(vector)} dimensiones y el índice usa {dimensiones}")
    recortado = vector[:dimensiones]
    norma = math.sqrt(sum(x * x for x in recortado))
    return [x / norma for x in recortado] if norma else recortado
