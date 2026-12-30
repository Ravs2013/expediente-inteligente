"""Acciones comunes de las pruebas de integración: ingresar un caso y procesarlo."""

from __future__ import annotations

from typing import Any

import pytest
from app.expedientes.almacen import Cola, Mensaje
from app.expedientes.procesador import Procesador
from app.expedientes.recepcion import Archivo, NuevoExpediente
from app.expedientes.servicio import ServicioExpedientes
from app.expedientes.valores import hoy_lima
from azure.core.exceptions import ServiceRequestError

from tests.dobles import ANALISTA
from tests.documentos import crear_caso


async def ingresar(servicio: ServicioExpedientes, clave: str) -> str:
    caso = crear_caso(clave, hoy_lima())
    nuevo = NuevoExpediente(
        proceso=caso.proceso,
        archivos=[Archivo(d.nombre, d.pdf) for d in caso.documentos],
        canal=caso.canal,
        region=caso.region,
        cliente=caso.cliente,
        dni=caso.dni,
        solicitud=caso.solicitud,
    )
    return await servicio.crear(nuevo, ANALISTA)


async def atender_siguiente(servicio: ServicioExpedientes) -> Mensaje:
    """Recibe un mensaje de la cola y lo procesa."""
    [mensaje] = await servicio.cola.recibir(1, 60)
    await Procesador(servicio).atender(mensaje)
    return mensaje


def interrumpir_cola(monkeypatch: pytest.MonkeyPatch, cola: Cola) -> None:
    """Hace fallar los envíos a la cola, como si Azure Storage no respondiera."""

    async def enviar(contenido: dict[str, Any]) -> None:
        raise ServiceRequestError("sin conexión")

    monkeypatch.setattr(cola, "enviar", enviar)


async def procesar(servicio: ServicioExpedientes, clave: str) -> dict[str, Any]:
    """Ingresa un caso, lo procesa y devuelve su detalle."""
    numero = await ingresar(servicio, clave)
    await atender_siguiente(servicio)
    return await servicio.detalle(numero)
