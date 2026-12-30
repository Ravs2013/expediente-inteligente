"""Ejecuta la ingesta: ``python -m ingesta [--forzar]``.

Crea o actualiza el índice y sincroniza la carpeta incluida y, si se configuró una cuenta de almacenamiento, el contenedor de
Blob Storage. En Azure corre como tarea programada. Termina con código 1 si algún documento falló.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime

import httpx
from azure.identity.aio import DefaultAzureCredential
from azure.search.documents.aio import SearchClient
from azure.search.documents.indexes.aio import SearchIndexClient
from azure.storage.blob.aio import BlobServiceClient

from .config import Settings, get_settings
from .embeddings import Embeddings
from .fuentes import CarpetaLocal, ContenedorBlob, Fuente
from .indexador import Indexador
from .indice import definir_indice

log = logging.getLogger("expediente.ingesta")
_ATRIBUTOS_ESTANDAR = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class FormatoJson(logging.Formatter):
    """Un objeto JSON por registro, con los campos de ``extra``."""

    def format(self, record: logging.LogRecord) -> str:
        datos = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "nivel": record.levelname, "logger": record.name}
        datos |= {"mensaje": record.getMessage(), **{k: v for k, v in record.__dict__.items() if k not in _ATRIBUTOS_ESTANDAR}}
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_registros(nivel: str) -> None:
    salida = logging.StreamHandler(sys.stdout)
    salida.setFormatter(FormatoJson())
    logging.basicConfig(level=nivel, handlers=[salida], force=True)
    for ruidoso in ("azure", "httpx", "httpcore", "pypdf"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)


@asynccontextmanager
async def abrir_fuentes(settings: Settings, credencial: DefaultAzureCredential) -> AsyncIterator[list[Fuente]]:
    local = CarpetaLocal(settings.carpeta_conocimiento)
    if not settings.azure_storage_account_name:
        yield [local]
        return
    url = f"https://{settings.azure_storage_account_name}.blob.core.windows.net"
    async with BlobServiceClient(url, credential=credencial) as blobs:
        yield [local, ContenedorBlob(blobs.get_container_client(settings.contenedor_conocimiento))]


async def ejecutar(settings: Settings, *, forzar: bool) -> int:
    """Sincroniza todas las fuentes y devuelve cuántos documentos fallaron."""
    errores = 0
    async with (
        DefaultAzureCredential(managed_identity_client_id=settings.azure_client_id) as credencial,
        SearchIndexClient(settings.azure_search_endpoint, credencial) as indices,
        SearchClient(settings.azure_search_endpoint, settings.azure_search_index, credencial) as busqueda,
        httpx.AsyncClient(timeout=60) as http,
        abrir_fuentes(settings, credencial) as fuentes,
    ):
        await indices.create_or_update_index(definir_indice(settings.azure_search_index, settings.embedding_dimensiones))
        clave = settings.gemini_api_key.get_secret_value()
        embeddings = Embeddings(http, settings.gemini_base_url, clave, settings.nombre_modelo, settings.embedding_dimensiones)
        indexador = Indexador(busqueda, embeddings, settings)
        for fuente in fuentes:
            resumen = await indexador.sincronizar(fuente, forzar=forzar)
            log.info("Fuente sincronizada", extra={"fuente": fuente.prefijo.rstrip(":"), **asdict(resumen)})
            errores += resumen.errores
    return errores


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m ingesta", description="Carga la base de conocimiento en Azure AI Search")
    parser.add_argument("--forzar", action="store_true", help="vuelve a vectorizar los documentos aunque no hayan cambiado")
    argumentos = parser.parse_args()
    settings = get_settings()
    configurar_registros(settings.log_level)
    return 1 if asyncio.run(ejecutar(settings, forzar=argumentos.forzar)) else 0


if __name__ == "__main__":
    sys.exit(main())
