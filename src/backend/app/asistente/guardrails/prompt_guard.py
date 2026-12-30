"""Detector de inyección de prompts con Llama Prompt Guard 2 en Groq.

El modelo devuelve la probabilidad de ataque de un texto. Su ventana es de 512 tokens, por lo que se evalúa el inicio de
cada texto.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from ...config import Settings
from ...modelos.referencia import leer_modelo

log = logging.getLogger("expediente.asistente.prompt_guard")

MAX_CARACTERES = 1800  # cerca de 450 tokens
_ETIQUETAS_ATAQUE = ("MALICIOUS", "JAILBREAK", "INJECTION", "LABEL_1")
_ETIQUETAS_BENIGNAS = ("BENIGN", "LABEL_0")


class FormatoDesconocido(ValueError):
    """La respuesta del detector no es una probabilidad ni una etiqueta conocida."""


def leer_probabilidad(respuesta: str) -> float:
    """Probabilidad de ataque (0 a 1) a partir de un número o de una etiqueta."""
    texto = respuesta.strip()
    try:
        valor = float(texto)
    except ValueError:
        etiqueta = texto.upper()
        if any(e in etiqueta for e in _ETIQUETAS_ATAQUE):
            return 1.0
        if any(e in etiqueta for e in _ETIQUETAS_BENIGNAS):
            return 0.0
        raise FormatoDesconocido(texto[:80]) from None
    if not 0.0 <= valor <= 1.0:
        raise FormatoDesconocido(texto[:80])
    return valor


class PromptGuard:
    def __init__(self, http: httpx.AsyncClient, modelo: str, umbral: float) -> None:
        self._http = http
        self._modelo = modelo
        self._umbral = umbral

    @classmethod
    def desde_settings(cls, settings: Settings) -> PromptGuard | None:
        """Detector configurado, o ``None`` si el modelo está desactivado o no hay clave."""
        ref = leer_modelo(settings.modelo_guardia)
        clave = settings.clave(ref.proveedor) if ref else None
        if ref is None or clave is None:
            log.warning("Prompt Guard desactivado: queda el detector local de inyección")
            return None
        http = httpx.AsyncClient(base_url=settings.base_url(ref.proveedor), headers={"Authorization": f"Bearer {clave}"}, timeout=6.0)
        return cls(http, ref.modelo, settings.guardia_umbral)

    async def es_ataque(self, texto: str) -> bool:
        cuerpo = {"model": self._modelo, "messages": [{"role": "user", "content": texto[:MAX_CARACTERES]}]}
        respuesta = await self._http.post("/chat/completions", json=cuerpo)
        respuesta.raise_for_status()
        return leer_probabilidad(respuesta.json()["choices"][0]["message"]["content"]) >= self._umbral

    async def son_ataques(self, textos: list[str]) -> list[bool]:
        return list(await asyncio.gather(*(self.es_ataque(t) for t in textos)))

    async def cerrar(self) -> None:
        await self._http.aclose()
