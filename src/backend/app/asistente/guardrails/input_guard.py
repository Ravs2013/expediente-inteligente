"""Control de entrada: decide si una pregunta llega al asistente.

Capas, de la más barata a la más cara: longitud, detector local en español (inyección, extracción masiva de datos y
decisiones de crédito) y Llama Prompt Guard 2.

Si el detector externo falla, la pregunta continúa y la falla queda registrada: siguen activos el detector local, la
política del router y los filtros del proveedor de modelos.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from . import heuristics
from .prompt_guard import FormatoDesconocido, PromptGuard

log = logging.getLogger("expediente.asistente.input_guard")

_FALLAS_DEL_DETECTOR = (httpx.HTTPError, FormatoDesconocido, KeyError, IndexError)


@dataclass(frozen=True)
class ResultadoGuardia:
    """Motivo de bloqueo, o ``None`` si la pregunta puede continuar."""

    motivo: str | None = None
    capa: str | None = None

    @property
    def bloqueada(self) -> bool:
        return self.motivo is not None


class InputGuard:
    def __init__(self, max_caracteres: int, prompt_guard: PromptGuard | None = None) -> None:
        self._max_caracteres = max_caracteres
        self._prompt_guard = prompt_guard

    async def revisar(self, pregunta: str) -> ResultadoGuardia:
        texto = pregunta.strip()
        if not texto:
            return ResultadoGuardia("vacio", "longitud")
        if len(texto) > self._max_caracteres:
            return ResultadoGuardia("longitud", "longitud")
        if motivo := heuristics.detectar(texto):
            return ResultadoGuardia(motivo, "local")
        if self._prompt_guard is None:
            return ResultadoGuardia()
        try:
            ataque = await self._prompt_guard.es_ataque(texto)
        except _FALLAS_DEL_DETECTOR as exc:
            log.warning("Prompt Guard no disponible", extra={"error": type(exc).__name__})
            return ResultadoGuardia()
        return ResultadoGuardia("inyeccion", "prompt_guard") if ataque else ResultadoGuardia()

    async def documentos_atacados(self, documentos: list[str]) -> list[bool]:
        """Por cada documento recuperado, si trae instrucciones ocultas (inyección indirecta)."""
        locales = [heuristics.detectar(d) == "inyeccion" for d in documentos]
        if self._prompt_guard is None or not documentos:
            return locales
        try:
            externos = await self._prompt_guard.son_ataques(documentos)
        except _FALLAS_DEL_DETECTOR as exc:
            log.warning("Prompt Guard no disponible para los documentos", extra={"error": type(exc).__name__})
            return locales
        return [a or b for a, b in zip(locales, externos, strict=True)]

    async def cerrar(self) -> None:
        if self._prompt_guard is not None:
            await self._prompt_guard.cerrar()
