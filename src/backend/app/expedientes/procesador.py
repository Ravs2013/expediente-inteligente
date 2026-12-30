"""Procesador de expedientes: consume la cola y ejecuta el pipeline.

En Azure es un Container App sin ingreso, con su propia identidad y una regla de escalado KEDA según la longitud de la cola.
Cada mensaje queda oculto mientras se procesa:

- si el pipeline falla con un error reintentable, el mensaje se pospone con espera creciente;
- ante un error no reintentable, o tras ``PROCESADOR_MAX_ENTREGAS`` entregas, el expediente queda en ``error`` y el mensaje
  pasa a la cola de no procesados.

Ejecución: ``python -m app.expedientes.procesador``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import signal

from azure.core.exceptions import AzureError

from ..arranque import ejecutar, entorno
from ..modelos.registro import RegistroLlamadas
from .almacen import Mensaje
from .dominio import SISTEMA, Estado
from .pipeline import ACTOR, ErrorPipeline
from .servicio import ServicioExpedientes, abrir_expedientes
from .valores import plural

log = logging.getLogger("expediente.procesador")

ESPERAS_REINTENTO_S = (20, 60, 180)
ESPERA_COLA_CAIDA_S = 5.0
ESPERA_CIERRE_S = 25.0
_NUMERO_EXPEDIENTE = re.compile(r"EXP-\d{4}-\d{6}")


class Procesador:
    def __init__(self, servicio: ServicioExpedientes) -> None:
        self._servicio = servicio
        self._settings = servicio.settings
        self._en_curso: set[asyncio.Task[None]] = set()

    async def ejecutar(self, detener: asyncio.Event) -> None:
        """Atiende la cola hasta que se active ``detener``; luego espera a los expedientes en curso."""
        log.info("Procesador en espera de expedientes", extra={"cola": self._settings.cola_expedientes})
        while not detener.is_set():
            libres = self._settings.procesador_concurrencia - len(self._en_curso)
            if libres == 0:
                await asyncio.wait(self._en_curso, return_when=asyncio.FIRST_COMPLETED)
                continue
            try:
                mensajes = await self._servicio.cola.recibir(libres, self._settings.procesador_visibilidad_s)
            except AzureError:
                log.exception("No se pudo leer la cola")
                await _esperar(detener, ESPERA_COLA_CAIDA_S)
                continue
            for mensaje in mensajes:
                tarea = asyncio.create_task(self.atender(mensaje))
                self._en_curso.add(tarea)
                tarea.add_done_callback(self._en_curso.discard)
            if not mensajes:
                await _esperar(detener, self._settings.procesador_espera_vacia_s)
        if self._en_curso:
            log.info("Se espera a los expedientes en curso", extra={"cantidad": len(self._en_curso)})
            await asyncio.wait(self._en_curso, timeout=ESPERA_CIERRE_S)

    async def atender(self, mensaje: Mensaje) -> None:
        """Procesa un mensaje y decide su destino: eliminarlo, posponerlo o descartarlo."""
        expediente_id = str(mensaje.contenido.get("expediente_id") or "")
        if not _NUMERO_EXPEDIENTE.fullmatch(expediente_id):
            log.error("Mensaje sin un número de expediente válido", extra={"mensaje_id": mensaje.id})
            await self._servicio.cola.descartar(mensaje, "mensaje_invalido")
            return
        try:
            estado = await self._servicio.pipeline.procesar(expediente_id)
        except ErrorPipeline as error:
            await self._resolver_fallo(mensaje, expediente_id, error)
            return
        await self._servicio.cola.eliminar(mensaje)
        log.info("Expediente procesado", extra={"expediente": expediente_id, "estado": estado, "entrega": mensaje.entregas})

    async def _resolver_fallo(self, mensaje: Mensaje, expediente_id: str, error: ErrorPipeline) -> None:
        repo = self._servicio.repo
        restantes = self._settings.procesador_max_entregas - mensaje.entregas
        if error.reintentable and restantes > 0:
            espera = ESPERAS_REINTENTO_S[min(mensaje.entregas, len(ESPERAS_REINTENTO_S)) - 1]
            await self._servicio.cola.posponer(mensaje, espera)
            await repo.actualizar_expediente(expediente_id, estado=Estado.RECIBIDO.value)
            texto = f"Reintento automático en {espera} s ({plural(restantes, 'intento restante', 'intentos restantes')})."
            await repo.evento(expediente_id, error.etapa, "reintento", texto, actor=ACTOR, detalle={"tipo": error.tipo, "espera_s": espera})
            return
        causa = "se agotaron los reintentos automáticos" if error.reintentable else "este tipo de error no se resuelve reintentando"
        texto = f"El expediente queda en error: {causa}. Revisa la sugerencia y usa «Reintentar» cuando esté resuelto."
        await repo.evento(expediente_id, SISTEMA, "error", texto, actor=ACTOR, detalle={"tipo": error.tipo, "sugerencia": error.sugerencia})
        await self._servicio.cola.descartar(mensaje, error.tipo)
        datos = {"expediente": expediente_id, "etapa": error.etapa, "tipo_error": error.tipo, "entregas": mensaje.entregas}
        log.error("Expediente no procesado", extra=datos)


async def _esperar(evento: asyncio.Event, segundos: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(evento.wait(), timeout=segundos)


async def principal() -> None:
    detener = asyncio.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(senal, detener.set)
    async with (
        entorno("expediente-procesador") as (settings, pool),
        RegistroLlamadas(pool, "procesador").activo(),
        abrir_expedientes(settings, pool) as servicio,
    ):
        await Procesador(servicio).ejecutar(detener)


if __name__ == "__main__":
    ejecutar(principal)
