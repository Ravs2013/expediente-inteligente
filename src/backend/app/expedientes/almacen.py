"""Documentos en Blob Storage y cola de trabajo en Storage Queues.

En Azure se accede con identidad administrada: la cuenta no admite claves. En desarrollo,
``AZURE_STORAGE_CONNECTION_STRING`` apunta a Azurite.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

from azure.core.exceptions import AzureError, ResourceExistsError
from azure.storage.blob import ContentSettings
from azure.storage.blob.aio import BlobServiceClient, ContainerClient
from azure.storage.queue.aio import QueueClient, QueueServiceClient

from ..config import ConfiguracionInvalida, Settings
from ..db.conexion import credencial_azure

log = logging.getLogger("expediente.almacen")

SUFIJO_NO_PROCESADOS = "-no-procesados"

REINTENTOS: dict[str, Any] = {"initial_backoff": 1, "increment_base": 2, "random_jitter_range": 1, "retry_total": 2}
"""Los reintentos por defecto del SDK esperan cerca de un minuto: demasiado para quien está ingresando un expediente."""


@dataclass
class Mensaje:
    """Mensaje recibido de la cola. ``recibo`` cambia cada vez que se pospone."""

    id: str
    recibo: str | None
    entregas: int
    contenido: dict[str, Any] = field(default_factory=dict)


class Almacen(Protocol):
    async def guardar(self, ruta: str, datos: bytes) -> None: ...

    async def leer(self, ruta: str) -> bytes: ...


class Cola(Protocol):
    async def enviar(self, contenido: dict[str, Any]) -> None: ...

    async def recibir(self, maximo: int, visibilidad_s: int) -> list[Mensaje]: ...

    async def eliminar(self, mensaje: Mensaje) -> None: ...

    async def posponer(self, mensaje: Mensaje, segundos: int) -> None: ...

    async def descartar(self, mensaje: Mensaje, motivo: str) -> None:
        """Mueve el mensaje a la cola de no procesados, para revisión."""
        ...

    async def longitud(self) -> int | None:
        """Cantidad aproximada de mensajes en espera, o ``None`` si no se puede consultar."""
        ...


class AlmacenBlob:
    def __init__(self, contenedor: ContainerClient) -> None:
        self._contenedor = contenedor

    async def guardar(self, ruta: str, datos: bytes) -> None:
        await self._contenedor.upload_blob(ruta, datos, overwrite=True, content_settings=ContentSettings(content_type="application/pdf"))

    async def leer(self, ruta: str) -> bytes:
        descarga = await self._contenedor.download_blob(ruta)
        return await descarga.readall()


class ColaStorage:
    def __init__(self, cola: QueueClient, no_procesados: QueueClient) -> None:
        self._cola = cola
        self._no_procesados = no_procesados

    async def enviar(self, contenido: dict[str, Any]) -> None:
        await self._cola.send_message(json.dumps(contenido, ensure_ascii=False))

    async def recibir(self, maximo: int, visibilidad_s: int) -> list[Mensaje]:
        return [
            Mensaje(m.id, m.pop_receipt, int(m.dequeue_count or 1), _leer_contenido(m.content))
            async for m in self._cola.receive_messages(max_messages=maximo, visibility_timeout=visibilidad_s)
        ]

    async def eliminar(self, mensaje: Mensaje) -> None:
        await self._cola.delete_message(mensaje.id, mensaje.recibo)

    async def posponer(self, mensaje: Mensaje, segundos: int) -> None:
        actualizado = await self._cola.update_message(mensaje.id, mensaje.recibo, visibility_timeout=segundos)
        mensaje.recibo = actualizado.pop_receipt

    async def descartar(self, mensaje: Mensaje, motivo: str) -> None:
        await self._no_procesados.send_message(json.dumps({**mensaje.contenido, "descartado_por": motivo}, ensure_ascii=False))
        await self.eliminar(mensaje)

    async def longitud(self) -> int | None:
        try:
            propiedades = await self._cola.get_queue_properties()
        except AzureError as exc:
            log.warning("No se pudo consultar la cola", extra={"error": type(exc).__name__})
            return None
        return int(propiedades.approximate_message_count or 0)


def _leer_contenido(texto: str) -> dict[str, Any]:
    """Contenido JSON del mensaje, o vacío si no es un objeto (el procesador lo descarta)."""
    try:
        contenido = json.loads(texto)
    except json.JSONDecodeError:
        return {}
    return contenido if isinstance(contenido, dict) else {}


@asynccontextmanager
async def abrir_almacenamiento(settings: Settings) -> AsyncIterator[tuple[AlmacenBlob, ColaStorage]]:
    """Clientes de Blob Storage y Storage Queues según la configuración."""
    cadena = settings.azure_storage_connection_string
    if cadena is not None:
        blobs = BlobServiceClient.from_connection_string(cadena.get_secret_value(), **REINTENTOS)
        colas = QueueServiceClient.from_connection_string(cadena.get_secret_value(), **REINTENTOS)
    elif cuenta := settings.azure_storage_account_name:
        credencial = credencial_azure(settings.azure_client_id)
        blobs = BlobServiceClient(f"https://{cuenta}.blob.core.windows.net", credential=credencial, **REINTENTOS)
        colas = QueueServiceClient(f"https://{cuenta}.queue.core.windows.net", credential=credencial, **REINTENTOS)
    else:
        raise ConfiguracionInvalida("Falta AZURE_STORAGE_ACCOUNT_NAME (o AZURE_STORAGE_CONNECTION_STRING en desarrollo)")
    async with blobs, colas:
        contenedor = blobs.get_container_client(settings.contenedor_expedientes)
        cola = colas.get_queue_client(settings.cola_expedientes)
        no_procesados = colas.get_queue_client(settings.cola_expedientes + SUFIJO_NO_PROCESADOS)
        if cadena is not None:  # en Azure los crea la infraestructura
            for recurso in (contenedor.create_container(), cola.create_queue(), no_procesados.create_queue()):
                try:
                    await recurso
                except ResourceExistsError:
                    continue
        yield AlmacenBlob(contenedor), ColaStorage(cola, no_procesados)
