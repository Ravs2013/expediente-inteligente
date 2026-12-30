"""Retención de datos: elimina las conversaciones del asistente sin actividad en ``RETENCION_DIAS`` días.

Ejecución: ``python -m app.tareas.retencion``.
"""

from __future__ import annotations

import logging

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ..arranque import ejecutar, entorno
from ..asistente.repositorio import ConversacionesPostgres

log = logging.getLogger("expediente.tareas.retencion")


async def principal() -> int:
    """Devuelve cuántas conversaciones se eliminaron."""
    async with entorno("expediente-retencion") as (settings, pool):
        hilos = await ConversacionesPostgres(pool).eliminar_anteriores(settings.retencion_dias)
        checkpointer = AsyncPostgresSaver(pool)
        for hilo_id in hilos:
            await checkpointer.adelete_thread(hilo_id)
        log.info("Retención aplicada", extra={"conversaciones": len(hilos), "dias": settings.retencion_dias})
        return len(hilos)


if __name__ == "__main__":
    ejecutar(principal)
