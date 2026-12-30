"""Arranque de los procesos que no son la API (procesador y tareas): observabilidad, política de modelos y base de datos."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from .config import Settings, get_settings
from .db.conexion import Pool, abrir_pool
from .modelos.resiliencia import Politica, configurar
from .observabilidad import configurar_observabilidad, enviar_pendientes

log = logging.getLogger("expediente.arranque")

INTENTOS_DE_CONEXION = 30
ESPERA_ENTRE_INTENTOS_S = 10.0


async def _esperar_pool(settings: Settings) -> Pool:
    """Abre el pool. En un despliegue nuevo, el rol de esta identidad lo crea la API al arrancar: se espera a que exista."""
    for intento in range(1, INTENTOS_DE_CONEXION + 1):
        try:
            return await abrir_pool(settings)
        except (OperationalError, PoolTimeout) as exc:
            if intento == INTENTOS_DE_CONEXION:
                raise
            log.info("PostgreSQL no disponible para esta identidad", extra={"intento": intento, "error": type(exc).__name__})
            await asyncio.sleep(ESPERA_ENTRE_INTENTOS_S)
    raise AssertionError("inalcanzable")


@asynccontextmanager
async def entorno(servicio: str) -> AsyncIterator[tuple[Settings, Pool]]:
    """Configuración y pool listos para usar; al salir cierra el pool y envía la telemetría pendiente."""
    settings = get_settings()
    configurar_observabilidad(settings.log_level, settings.applicationinsights_connection_string, servicio)
    configurar(Politica.desde_settings(settings))
    try:
        pool = await _esperar_pool(settings)
        async with pool:
            yield settings, pool
    finally:
        enviar_pendientes()


def ejecutar(principal: Callable[[], Awaitable[Any]]) -> None:
    """Corre una tarea asíncrona hasta que termine."""

    async def _correr() -> None:
        await principal()

    asyncio.run(_correr())
