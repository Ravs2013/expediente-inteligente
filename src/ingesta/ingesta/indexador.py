"""Carga incremental del índice.

Un documento se vuelve a vectorizar solo si cambió su contenido, su visibilidad, el modelo de embeddings o la forma de
fragmentarlo. Los documentos que ya no están en su fuente se eliminan del índice.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from azure.search.documents.aio import SearchClient

from .config import Settings
from .embeddings import Embeddings
from .fragmentos import fragmentar
from .fuentes import Fuente
from .modelos import Documento, Fragmento

log = logging.getLogger("expediente.ingesta.indexador")

LOTE_INDICE = 500


@dataclass
class Resumen:
    indexados: int = 0
    sin_cambios: int = 0
    eliminados: int = 0
    fragmentos: int = 0
    errores: int = 0


class Indexador:
    def __init__(self, busqueda: SearchClient, embeddings: Embeddings, settings: Settings) -> None:
        self._busqueda = busqueda
        self._embeddings = embeddings
        self._settings = settings

    async def sincronizar(self, fuente: Fuente, *, forzar: bool = False) -> Resumen:
        """Deja el índice igual a la fuente. El fallo de un documento no detiene la carga de los demás."""
        resumen, vigentes = Resumen(), set[str]()
        huellas = await self._huellas(fuente.prefijo)
        async for documento in fuente.documentos():
            vigentes.add(documento.id)
            huella = self._huella(documento)
            if not forzar and huellas.get(documento.id) == huella:
                resumen.sin_cambios += 1
                continue
            try:
                resumen.fragmentos += await self._indexar(documento, huella)
                resumen.indexados += 1
            except Exception:
                resumen.errores += 1
                log.exception("No se pudo indexar el documento", extra={"documento": documento.id})
        for ausente in huellas.keys() - vigentes:
            await self._eliminar(ausente, vigentes=set())
            resumen.eliminados += 1
        return resumen

    def _huella(self, documento: Documento) -> str:
        s = self._settings
        return documento.huella(s.modelo_embeddings, s.embedding_dimensiones, s.fragmento_caracteres, s.fragmento_solape)

    async def _huellas(self, prefijo: str) -> dict[str, str]:
        """Huella de cada documento de la fuente que ya está en el índice."""
        siguiente = f"{prefijo[:-1]}{chr(ord(prefijo[-1]) + 1)}"  # cota superior del rango de identificadores
        filtro = f"parent_id ge '{prefijo}' and parent_id lt '{siguiente}' and chunk_index eq 0"
        resultados = await self._busqueda.search(search_text="*", filter=filtro, select=["parent_id", "content_hash"])
        return {r["parent_id"]: r["content_hash"] async for r in resultados}

    async def _indexar(self, documento: Documento, huella: str) -> int:
        s = self._settings
        fragmentos = fragmentar(documento, caracteres=s.fragmento_caracteres, solape=s.fragmento_solape)
        filas = [self._fila(documento, f, v, huella) async for f, v in self._vectorizar(documento, fragmentos)]
        for inicio in range(0, len(filas), LOTE_INDICE):
            await self._busqueda.merge_or_upload_documents(filas[inicio : inicio + LOTE_INDICE])
        await self._eliminar(documento.id, vigentes={f.id for f in fragmentos})
        log.info("Documento indexado", extra={"documento": documento.id, "fragmentos": len(filas)})
        return len(filas)

    async def _vectorizar(self, documento: Documento, fragmentos: list[Fragmento]) -> AsyncIterator[tuple[Fragmento, list[float]]]:
        lote = self._settings.embedding_lote
        for inicio in range(0, len(fragmentos), lote):
            grupo = fragmentos[inicio : inicio + lote]
            for par in zip(grupo, await self._embeddings.documentos(documento.titulo, [f.contenido for f in grupo]), strict=True):
                yield par

    @staticmethod
    def _fila(documento: Documento, fragmento: Fragmento, vector: list[float], huella: str) -> dict[str, Any]:
        return {
            "id": fragmento.id,
            "parent_id": documento.id,
            "title": documento.titulo,
            "content": fragmento.contenido,
            "content_vector": vector,
            "doc_type": documento.tipo,
            "allowed_roles": list(documento.roles),
            "fecha": f"{documento.fecha}T00:00:00Z" if documento.fecha else None,
            "source_uri": documento.uri,
            "page": fragmento.pagina,
            "chunk_index": fragmento.orden,
            "content_hash": huella,
            "ingested_at": datetime.now(UTC).isoformat(),
        }

    async def _eliminar(self, documento_id: str, *, vigentes: set[str]) -> None:
        """Elimina los fragmentos del documento que no están en ``vigentes``."""
        filtro = f"parent_id eq '{documento_id.replace("'", "''")}'"
        resultados = await self._busqueda.search(search_text="*", filter=filtro, select=["id"])
        if sobrantes := [{"id": r["id"]} async for r in resultados if r["id"] not in vigentes]:
            await self._busqueda.delete_documents(sobrantes)
