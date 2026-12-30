"""Operaciones de las personas sobre los expedientes. Cada una queda auditada y en la línea de tiempo."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from azure.core.exceptions import AzureError, ResourceNotFoundError

from ..acceso.modelos import Usuario
from ..config import Settings
from ..db.conexion import Pool
from ..prompting import catalogo_de
from .almacen import Almacen, Cola, abrir_almacenamiento
from .dominio import ACCIONES_FINALES, TIPOS, Estado
from .extraccion import MotorExtraccion
from .pipeline import Pipeline
from .recepcion import NuevoExpediente, Recepcion
from .repositorio import Fila, RepositorioExpedientes


class NoEncontrado(LookupError):
    """El expediente, el documento o el campo no existe."""


class OperacionInvalida(ValueError):
    """El estado del expediente no admite la operación."""


@dataclass(frozen=True)
class ServicioExpedientes:
    settings: Settings
    repo: RepositorioExpedientes
    almacen: Almacen
    cola: Cola
    motor: MotorExtraccion
    pipeline: Pipeline
    recepcion: Recepcion

    # ------------------------------------------------------------------ ingreso y consulta
    async def crear(self, nuevo: NuevoExpediente, usuario: Usuario) -> str:
        return await self.recepcion.recibir(nuevo, usuario)

    async def detalle(self, expediente_id: str) -> Fila:
        detalle = await self.repo.detalle(expediente_id)
        if detalle is None:
            raise NoEncontrado("Expediente no encontrado")
        return detalle

    async def revelar(self, expediente_id: str, campo: str, documento_id: str | None, usuario: Usuario) -> Any:
        """Valor completo de un dato enmascarado."""
        if documento_id is None:
            if campo != "dni":
                raise NoEncontrado("Campo no encontrado")
            valor = (await self._expediente(expediente_id))["dni"]
        else:
            campos = (await self.repo.campos(expediente_id)).get(documento_id, {})
            if campo not in campos:
                raise NoEncontrado("Campo no encontrado")
            valor = campos[campo]["valor"]
        await self.repo.auditar(expediente_id, usuario, "revelar_dato", {"campo": campo, "documento_id": documento_id})
        return valor

    async def abrir_documento(self, documento_id: str, usuario: Usuario) -> bytes:
        """PDF original del documento."""
        documento = await self._documento(documento_id)
        try:
            contenido = await self.almacen.leer(documento["ruta"])
        except ResourceNotFoundError as exc:
            raise NoEncontrado("El archivo ya no está en el almacenamiento") from exc
        await self.repo.auditar(documento["expediente_id"], usuario, "ver_documento", {"documento_id": documento_id})
        return contenido

    # ------------------------------------------------------------------ revisión
    async def corregir_campo(self, documento_id: str, clave: str, valor: Any, motivo: str | None, usuario: Usuario) -> str:
        """Corrige un campo, recalcula reglas y recomendación, y devuelve el número del expediente."""
        documento = await self._documento(documento_id)
        tipo = TIPOS.get(documento["tipo"])
        if tipo is None or not await self.repo.corregir_campo(documento_id, clave, valor, usuario.nombre, motivo):
            raise NoEncontrado("Campo no encontrado")
        expediente_id: str = documento["expediente_id"]
        etiqueta = tipo.etiqueta(clave)
        await self.repo.auditar(expediente_id, usuario, "corregir_campo", {"documento_id": documento_id, "campo": clave, "motivo": motivo})
        # El valor no se escribe en la línea de tiempo: puede ser un dato personal.
        mensaje = f"{usuario.nombre} corrigió «{etiqueta}» en {tipo.nombre.lower()}{f' ({motivo})' if motivo else ''}."
        await self.repo.evento_de_usuario(expediente_id, usuario, "info", mensaje, documento_id=documento_id)
        await self.pipeline.validar(expediente_id, actor=usuario.actor, motivo=f"la corrección de «{etiqueta}»")
        return expediente_id

    async def reclasificar(self, documento_id: str, tipo: str, usuario: Usuario) -> str:
        """Asigna el tipo de un documento y vuelve a encolar el expediente para extraer sus campos."""
        nombre_tipo = TIPOS[tipo].nombre.lower()
        documento = await self._documento(documento_id)
        if documento["estado"] == "invalido":
            raise OperacionInvalida("El documento no se puede procesar.")
        await self.repo.eliminar_campos(documento_id)
        await self.repo.actualizar_documento(documento_id, tipo=tipo, tipo_corregido=True, estado="clasificado", confianza_clasificacion=1)
        expediente_id: str = documento["expediente_id"]
        await self.repo.auditar(expediente_id, usuario, "reclasificar", {"documento_id": documento_id, "tipo": tipo, "anterior": documento["tipo"]})
        mensaje = f"{usuario.nombre} clasificó «{documento['nombre_archivo']}» como {nombre_tipo}: se vuelve a extraer."
        await self.repo.evento_de_usuario(expediente_id, usuario, "info", mensaje, documento_id=documento_id)
        await self._encolar(expediente_id, "reclasificacion")
        return expediente_id

    async def reintentar(self, expediente_id: str, usuario: Usuario) -> None:
        """Vuelve a encolar un expediente que quedó en error."""
        expediente = await self._expediente(expediente_id)
        if expediente["estado"] != Estado.ERROR:
            raise OperacionInvalida("Solo se reintentan los expedientes en error.")
        await self.repo.auditar(expediente_id, usuario, "reintentar")
        await self.repo.evento_de_usuario(expediente_id, usuario, "info", f"{usuario.nombre} solicitó reintentar el procesamiento.")
        await self._encolar(expediente_id, "reintento")

    async def decidir(self, expediente_id: str, accion: str, nota: str | None, segundos: float, usuario: Usuario) -> None:
        """Registra la decisión final del analista y cierra el expediente."""
        await self._expediente(expediente_id)
        minutos = round(segundos / 60, 2)
        if not await self.repo.cerrar(expediente_id, accion=accion, nota=nota, usuario=usuario.nombre, minutos=minutos):
            raise OperacionInvalida("El expediente aún se está procesando o ya está cerrado.")
        await self.repo.auditar(expediente_id, usuario, "decidir", {"accion": accion, "minutos_revision": minutos})
        tiempo = f", con {minutos:.1f} min de revisión" if minutos else ""
        mensaje = f"Decisión de {usuario.nombre}: {ACCIONES_FINALES[accion].lower()}{tiempo}."
        await self.repo.evento_de_usuario(expediente_id, usuario, "ok", mensaje, detalle={"accion": accion, "nota": nota})

    async def reabrir(self, expediente_id: str, usuario: Usuario) -> None:
        if not await self.repo.reabrir(expediente_id):
            raise OperacionInvalida("Solo se reabren los expedientes cerrados.")
        await self.repo.auditar(expediente_id, usuario, "reabrir")
        await self.repo.evento_de_usuario(expediente_id, usuario, "info", f"{usuario.nombre} reabrió el expediente.")

    # ------------------------------------------------------------------ utilidades
    async def _expediente(self, expediente_id: str) -> Fila:
        expediente = await self.repo.expediente(expediente_id)
        if expediente is None:
            raise NoEncontrado("Expediente no encontrado")
        return expediente

    async def _documento(self, documento_id: str) -> Fila:
        documento = await self.repo.documento(documento_id)
        if documento is None:
            raise NoEncontrado("Documento no encontrado")
        return documento

    async def _encolar(self, expediente_id: str, motivo: str) -> None:
        """Entrega el expediente al procesador. Si la cola no responde, conserva su estado para repetir la operación."""
        anterior = (await self._expediente(expediente_id))["estado"]
        await self.repo.actualizar_expediente(expediente_id, estado=Estado.RECIBIDO.value)
        try:
            await self.cola.enviar({"expediente_id": expediente_id, "motivo": motivo})
        except AzureError:
            await self.repo.actualizar_expediente(expediente_id, estado=anterior)
            raise


@asynccontextmanager
async def abrir_expedientes(settings: Settings, pool: Pool) -> AsyncIterator[ServicioExpedientes]:
    """Componentes del pipeline, compartidos por la API y el procesador."""
    repo = RepositorioExpedientes(pool)
    motor = MotorExtraccion(settings, catalogo_de(settings))
    async with abrir_almacenamiento(settings) as (almacen, cola):
        try:
            yield ServicioExpedientes(settings, repo, almacen, cola, motor, Pipeline(repo, almacen, motor), Recepcion(repo, almacen, cola, settings))
        finally:
            await motor.cerrar()
