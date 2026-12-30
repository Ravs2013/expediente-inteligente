"""Etapa de recepción, en la API: valida y guarda los PDF, crea el expediente y lo encola para el procesador."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from azure.core.exceptions import AzureError

from ..acceso.modelos import Usuario
from ..config import Settings
from .almacen import Almacen, Cola
from .dominio import PROCESOS, Etapa
from .pdf import InfoPdf, PdfInvalido, inspeccionar
from .repositorio import RepositorioExpedientes
from .valores import plural

MB = 1024 * 1024


class SolicitudInvalida(ValueError):
    """La carga no cumple los límites: no se crea el expediente."""


@dataclass(frozen=True)
class Archivo:
    nombre: str
    datos: bytes


@dataclass(frozen=True)
class NuevoExpediente:
    """Datos con los que se ingresa un expediente."""

    proceso: str
    archivos: list[Archivo]
    canal: str = "Web"
    region: str = "Lima"
    cliente: str | None = None
    dni: str | None = None
    solicitud: dict[str, Any] = field(default_factory=dict)  # monto, plazo, crédito, tarjeta


class Recepcion:
    def __init__(self, repo: RepositorioExpedientes, almacen: Almacen, cola: Cola, settings: Settings) -> None:
        self._repo = repo
        self._almacen = almacen
        self._cola = cola
        self._settings = settings

    async def recibir(self, nuevo: NuevoExpediente, usuario: Usuario) -> str:
        """Crea el expediente, verifica y guarda sus documentos, lo encola y devuelve su número."""
        self._validar(nuevo)
        numero = await self._repo.crear_expediente(
            proceso=nuevo.proceso,
            canal=nuevo.canal,
            region=nuevo.region,
            solicitud=nuevo.solicitud,
            cliente=nuevo.cliente,
            dni=nuevo.dni,
            creado_por=usuario.nombre,
        )
        try:
            await self._ingresar(numero, nuevo, usuario)
        except AzureError:
            # Sin sus archivos o sin su mensaje en la cola quedaría detenido: se descarta para que se ingrese otra vez.
            await self._repo.eliminar_expediente(numero)
            raise
        return numero

    async def _ingresar(self, numero: str, nuevo: NuevoExpediente, usuario: Usuario) -> None:
        inicio = time.perf_counter()
        etapa = await self._repo.iniciar_etapa(numero, Etapa.RECEPCION, 1)
        await self._repo.auditar(numero, usuario, "crear", {"proceso": nuevo.proceso, "documentos": len(nuevo.archivos)})
        await self._evento(
            numero,
            "info",
            f"Expediente de {PROCESOS[nuevo.proceso].nombre.lower()} creado por {usuario.nombre} (canal {nuevo.canal}), con "
            f"{plural(len(nuevo.archivos), 'documento')}.",
            actor=usuario.actor,
        )
        vistos: dict[str, str] = {}
        rechazados = 0
        for orden, archivo in enumerate(nuevo.archivos, start=1):
            rechazados += not await self._recibir_archivo(numero, orden, archivo, vistos)
        await self._repo.cerrar_etapa(etapa, "alerta" if rechazados else "ok")
        await self._cola.enviar({"expediente_id": numero, "motivo": "nuevo"})
        await self._evento(
            numero,
            "alerta" if rechazados else "ok",
            f"Recepción completada en {time.perf_counter() - inicio:.1f} s"
            + (f", con {plural(rechazados, 'documento no procesable', 'documentos no procesables')}" if rechazados else "")
            + ". El expediente está en cola para el procesador.",
        )

    def _validar(self, nuevo: NuevoExpediente) -> None:
        maximo, maximo_mb = self._settings.max_documentos_por_expediente, self._settings.max_mb_por_documento
        if nuevo.proceso not in PROCESOS:
            raise SolicitudInvalida(f"Proceso desconocido: {nuevo.proceso}")
        if not nuevo.archivos:
            raise SolicitudInvalida("Adjunta al menos un documento PDF.")
        if len(nuevo.archivos) > maximo:
            raise SolicitudInvalida(f"El máximo es de {maximo} documentos por expediente.")
        if pesado := next((a for a in nuevo.archivos if len(a.datos) > maximo_mb * MB), None):
            raise SolicitudInvalida(f"«{pesado.nombre}» supera el máximo de {maximo_mb} MB.")
        if nuevo.dni and not (nuevo.dni.isdigit() and len(nuevo.dni) == 8):
            raise SolicitudInvalida("El DNI debe tener 8 dígitos.")

    async def _recibir_archivo(self, numero: str, orden: int, archivo: Archivo, vistos: dict[str, str]) -> bool:
        """Registra y guarda un documento; ``False`` si no se puede procesar."""
        try:
            info = inspeccionar(archivo.datos, max_paginas=self._settings.max_paginas_por_documento)
            if original := vistos.get(info.sha256):
                raise PdfInvalido("duplicado", f"Es el mismo archivo que «{original}».")
        except PdfInvalido as exc:
            error = {"codigo": exc.codigo, "mensaje": exc.mensaje}
            documento = await self._repo.agregar_documento(numero, orden, archivo.nombre, bytes=len(archivo.datos), estado="invalido", error=error)
            await self._guardar(numero, documento, archivo.datos)
            await self._evento(numero, "error", f"«{archivo.nombre}»: {exc.mensaje}", documento_id=documento, detalle={"tipo": exc.codigo})
            return False
        vistos[info.sha256] = archivo.nombre
        documento = await self._repo.agregar_documento(
            numero,
            orden,
            archivo.nombre,
            sha256=info.sha256,
            bytes=info.bytes,
            paginas=info.paginas,
            tiene_texto=info.tiene_texto,
            caracteres_texto=info.caracteres,
        )
        await self._guardar(numero, documento, archivo.datos)
        detalle = {"sha256": info.sha256, "paginas": info.paginas, "caracteres": info.caracteres}
        await self._evento(numero, "ok" if info.tiene_texto else "alerta", _descripcion(archivo.nombre, info), documento_id=documento, detalle=detalle)
        return True

    async def _guardar(self, numero: str, documento: str, datos: bytes) -> None:
        ruta = f"{numero}/{documento}.pdf"
        await self._almacen.guardar(ruta, datos)
        await self._repo.actualizar_documento(documento, ruta=ruta)

    async def _evento(self, numero: str, estado: Any, mensaje: str, *, actor: str = "api", **campos: Any) -> None:
        await self._repo.evento(numero, Etapa.RECEPCION, estado, mensaje, actor=actor, **campos)


def _descripcion(nombre: str, info: InfoPdf) -> str:
    tamano = f"{info.bytes / MB:.1f} MB" if info.bytes >= MB else f"{info.bytes / 1024:.0f} KB"
    datos = f"{plural(info.paginas, 'página')}, {tamano}"
    if info.tiene_texto:
        return f"«{nombre}» verificado: {datos}, con capa de texto."
    return f"«{nombre}» es un escaneo sin capa de texto ({datos}): se leerá como imagen."
