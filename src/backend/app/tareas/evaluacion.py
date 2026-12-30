"""Evaluación en línea: califica una muestra de los turnos reales del asistente.

La API guarda con sus fuentes una fracción de los turnos (``EVALUACION_MUESTRA``). Esta tarea los califica con un modelo juez
y deja el resultado en ``asistente.turnos.evaluacion`` y en la métrica ``expediente.asistente.evaluacion``:

- fundamentación (1 a 5): la respuesta está respaldada por sus fuentes;
- relevancia (1 a 5): la respuesta atiende la pregunta;
- citas (0 o 1): la respuesta cita al menos una fuente.

Ejecución: ``python -m app.tareas.evaluacion``.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from ..arranque import ejecutar, entorno
from ..asistente.dependencias import ModeloEstructurado
from ..asistente.graph.schemas import GroundednessVerdict, ScoreVerdict
from ..asistente.graph.sources import formatear_fuentes
from ..asistente.repositorio import ConversacionesPostgres, RepositorioConversaciones
from ..config import Settings
from ..modelos.chat import crear_cadena
from ..modelos.registro import RegistroLlamadas
from ..modelos.resiliencia import en_contexto
from ..modelos.salida_estructurada import SalidaEstructurada
from ..observabilidad import METRICAS
from ..prompting import CatalogoPrompts, catalogo_de

log = logging.getLogger("expediente.tareas.evaluacion")

MAX_TOKENS_JUEZ = 2000
_CITA = re.compile(r"\[\d{1,2}\]")


class Evaluador:
    def __init__(self, fundamentacion: ModeloEstructurado[GroundednessVerdict], relevancia: ModeloEstructurado[ScoreVerdict], prompts: CatalogoPrompts) -> None:
        self._fundamentacion = fundamentacion
        self._relevancia = relevancia
        self._prompts = prompts

    @classmethod
    def desde_settings(cls, settings: Settings) -> Evaluador:
        """Juez de ``MODELO_JUEZ`` o, si no está definido, el modelo rápido con su respaldo."""
        if settings.modelo_juez:
            jueces = crear_cadena(settings, settings.modelo_juez, None, "low", max_tokens=MAX_TOKENS_JUEZ)
        else:
            jueces = crear_cadena(settings, settings.modelo_rapido, settings.modelo_rapido_respaldo, "low", max_tokens=MAX_TOKENS_JUEZ)
        reparaciones = settings.salida_reparaciones
        return cls(
            SalidaEstructurada(jueces, GroundednessVerdict, max_reparaciones=reparaciones),
            SalidaEstructurada(jueces, ScoreVerdict, max_reparaciones=reparaciones),
            catalogo_de(settings),
        )

    async def calificar(self, turno: dict[str, Any]) -> dict[str, Any]:
        """Puntajes de un turno."""
        respuesta = turno["respuesta"]
        fuentes = formatear_fuentes([{**f, "tipo": "fuente"} for f in turno["contexto"]])
        with en_contexto(origen="evaluacion", operacion="evaluacion", turno_id=turno["turno_id"]):
            f = await self._fundamentacion.ainvoke(self._prompts["fundamentacion"].mensajes(fuentes=fuentes, respuesta=respuesta))
            r = await self._relevancia.ainvoke(self._prompts["relevancia"].mensajes(pregunta=turno["pregunta"], respuesta=respuesta))
        return {
            "groundedness": f.score,
            "grounded": f.grounded,
            "unsupported_claims": f.unsupported_claims,
            "relevance": r.score,
            "relevance_reason": r.reason,
            "citation": int(bool(_CITA.search(respuesta))),
            "prompts": [self._prompts["fundamentacion"].referencia, self._prompts["relevancia"].referencia],
            "evaluated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }

    async def calificar_pendientes(self, repo: RepositorioConversaciones, limite: int) -> int:
        """Califica los turnos muestreados. El fallo de un turno no detiene el lote."""
        evaluados = 0
        for turno in await repo.turnos_por_evaluar(limite):
            try:
                puntajes = await self.calificar(turno)
            except Exception:
                log.exception("No se pudo evaluar el turno", extra={"turno_id": turno["turno_id"]})
                continue
            await repo.guardar_evaluacion(turno["turno_id"], puntajes)
            for metrica in ("groundedness", "relevance", "citation"):
                METRICAS.evaluacion.record(puntajes[metrica], {"metrica": metrica, "intencion": turno["intencion"] or "sin_clasificar"})
            evaluados += 1
        return evaluados


async def principal() -> int:
    """Devuelve cuántos turnos se evaluaron."""
    async with entorno("expediente-evaluacion") as (settings, pool):
        async with RegistroLlamadas(pool, "evaluacion").activo():
            evaluados = await Evaluador.desde_settings(settings).calificar_pendientes(ConversacionesPostgres(pool), settings.evaluacion_lote)
        log.info("Evaluación en línea completada", extra={"turnos": evaluados})
        return evaluados


if __name__ == "__main__":
    ejecutar(principal)
