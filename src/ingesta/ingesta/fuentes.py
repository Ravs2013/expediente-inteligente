"""Fuentes de la base de conocimiento.

- Carpeta ``conocimiento/`` incluida en la imagen: documentos Markdown con ``tipo`` y ``fecha`` en su encabezado YAML.
- Contenedor de Blob Storage: archivos que agrega cada entidad. La carpeta define el tipo y quién los puede consultar, y los
  metadatos ``titulo``, ``tipo``, ``roles`` y ``fecha`` del blob, si existen, tienen prioridad.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol

import yaml
from azure.storage.blob import BlobProperties
from azure.storage.blob.aio import ContainerClient

from .modelos import ROLES, ROLES_OPERATIVOS, Documento, Seccion
from .texto import DocumentoSinTexto, extraer_secciones

log = logging.getLogger("expediente.ingesta.fuentes")

CARPETAS = {
    "normativa": ("normativa", ROLES),
    "politicas": ("politica", ROLES),
    "interno": ("interno", ROLES_OPERATIVOS),
}
SIN_CARPETA = ("documento", ROLES_OPERATIVOS)


class Fuente(Protocol):
    prefijo: str
    """Prefijo de los identificadores de sus documentos."""

    def documentos(self) -> AsyncIterator[Documento]: ...


class CarpetaLocal:
    prefijo = "local:"

    def __init__(self, carpeta: Path) -> None:
        self._carpeta = carpeta

    async def documentos(self) -> AsyncIterator[Documento]:
        for archivo in sorted(self._carpeta.glob("*.md")):
            yield leer_markdown(archivo)


def leer_markdown(archivo: Path) -> Documento:
    """Documento con encabezado YAML entre líneas ``---`` y título en el primer encabezado."""
    _, encabezado, cuerpo = archivo.read_text(encoding="utf-8").split("---\n", 2)
    datos: dict[str, Any] = yaml.safe_load(encabezado)
    titulo = next(linea.removeprefix("# ").strip() for linea in cuerpo.splitlines() if linea.startswith("# "))
    return Documento(
        id=f"{CarpetaLocal.prefijo}{archivo.stem}",
        titulo=titulo,
        tipo=datos["tipo"],
        secciones=(Seccion(cuerpo.strip()),),
        uri=datos.get("fuente"),
        fecha=str(datos["fecha"]),
    )


class ContenedorBlob:
    prefijo = "blob:"

    def __init__(self, contenedor: ContainerClient) -> None:
        self._contenedor = contenedor

    async def documentos(self) -> AsyncIterator[Documento]:
        async for blob in self._contenedor.list_blobs(include=["metadata"]):
            datos = await (await self._contenedor.download_blob(blob.name)).readall()
            try:
                yield self._documento(blob, extraer_secciones(blob.name, datos))
            except DocumentoSinTexto as exc:
                log.warning("Documento omitido", extra={"documento": blob.name, "motivo": str(exc)})

    def _documento(self, blob: BlobProperties, secciones: tuple[Seccion, ...]) -> Documento:
        carpeta, _, archivo = blob.name.rpartition("/")
        tipo, roles = CARPETAS.get(carpeta.split("/", 1)[0], SIN_CARPETA)
        metadatos = blob.metadata or {}
        return Documento(
            id=f"{self.prefijo}{blob.name}",
            titulo=metadatos.get("titulo") or archivo.rsplit(".", 1)[0].replace("_", " "),
            tipo=metadatos.get("tipo", tipo),
            secciones=secciones,
            roles=_roles(metadatos.get("roles")) or roles,
            uri=f"{self._contenedor.url}/{blob.name}",
            fecha=metadatos.get("fecha") or blob.last_modified.date().isoformat(),
        )


def _roles(texto: str | None) -> tuple[str, ...]:
    """Roles válidos de una lista separada por comas; uno desconocido se ignora, porque no debe ampliar el acceso."""
    pedidos = {rol.strip() for rol in (texto or "").split(",")}
    return tuple(rol for rol in ROLES if rol in pedidos)
