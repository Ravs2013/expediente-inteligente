"""Registro de las llamadas a modelos en ``obs.llamadas_modelo``.

Los intentos se encolan en memoria y una tarea los inserta por lotes, para no demorar la llamada. Si la base no responde,
se descartan con una advertencia: la observabilidad no debe detener el servicio.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ..db.conexion import Pool
from .resiliencia import Intento, observar

log = logging.getLogger("expediente.modelos.registro")

LOTE = 50
MAX_EN_COLA = 5000
ESPERA_LOTE_S = 0.5
ESPERA_CIERRE_S = 10.0

_INSERTAR = """
INSERT INTO obs.llamadas_modelo (ts, servicio, origen, operacion, proveedor, modelo, intento, resultado, tipo_error, estado_http,
    duracion_ms, espera_ms, tokens_entrada, tokens_salida, mensaje, expediente_id, documento_id, hilo_id, turno_id, usuario_hash)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


class RegistroLlamadas:
    def __init__(self, pool: Pool, servicio: str) -> None:
        self._pool = pool
        self._servicio = servicio
        self._cola: asyncio.Queue[Intento] = asyncio.Queue(maxsize=MAX_EN_COLA)

    @asynccontextmanager
    async def activo(self) -> AsyncIterator[RegistroLlamadas]:
        """Registra los intentos mientras dure el bloque y vacía la cola al salir."""
        tarea = asyncio.create_task(self._trabajar(), name="registro-llamadas")
        try:
            with observar(self._encolar):
                yield self
            await self.vaciar()
        finally:
            tarea.cancel()

    async def vaciar(self) -> None:
        """Espera a que se escriban los intentos pendientes."""
        try:
            async with asyncio.timeout(ESPERA_CIERRE_S):
                await self._cola.join()
        except TimeoutError:
            log.warning("Quedaron llamadas sin registrar", extra={"pendientes": self._cola.qsize()})

    def _encolar(self, intento: Intento) -> None:
        try:
            self._cola.put_nowait(intento)
        except asyncio.QueueFull:
            log.warning("La cola de registro de llamadas está llena: se descarta un intento")

    async def _trabajar(self) -> None:
        while True:
            lote = [await self._cola.get()]
            await asyncio.sleep(ESPERA_LOTE_S)
            while len(lote) < LOTE and not self._cola.empty():
                lote.append(self._cola.get_nowait())
            try:
                await self._insertar(lote)
            except Exception:
                log.exception("No se pudieron registrar las llamadas a modelos", extra={"cantidad": len(lote)})
            finally:
                for _ in lote:
                    self._cola.task_done()

    async def _insertar(self, lote: list[Intento]) -> None:
        filas = [
            (
                i.ts,
                self._servicio,
                i.contexto.origen,
                i.contexto.operacion,
                i.proveedor,
                i.modelo,
                i.numero,
                i.resultado,
                i.tipo_error,
                i.estado_http,
                i.duracion_ms,
                i.espera_ms,
                i.tokens_entrada,
                i.tokens_salida,
                i.mensaje,
                i.contexto.expediente_id,
                i.contexto.documento_id,
                i.contexto.hilo_id,
                i.contexto.turno_id,
                i.contexto.usuario_hash,
            )
            for i in lote
        ]
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.executemany(_INSERTAR, filas)
