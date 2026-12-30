"""Búsqueda híbrida en Azure AI Search: BM25 y vectores, fusionados con RRF y reordenados por el semantic ranker.

Cada usuario recupera solo los fragmentos visibles para su rol (security trimming).
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any, Protocol

import httpx
from azure.search.documents.aio import SearchClient
from azure.search.documents.models import VectorizedQuery, VectorQuery

from ...acceso.modelos import Rol, Usuario
from ...config import Settings
from ...db.conexion import credencial_azure
from ...modelos.embeddings import EmbeddingsGemini

log = logging.getLogger("expediente.asistente.rag")

CONFIGURACION_SEMANTICA = "default"
_CAMPOS = ["id", "title", "content", "doc_type", "source_uri", "page"]


@dataclass(frozen=True)
class Fragmento:
    """Fragmento recuperado de la base de conocimiento."""

    id: str
    title: str
    content: str
    doc_type: str | None = None
    source_uri: str | None = None
    page: int | None = None
    puntaje: float = 0.0  # 0 a 4, del semantic ranker

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


class Retriever(Protocol):
    async def buscar(self, consulta: str, usuario: Usuario, limite: int) -> list[Fragmento]:
        """Fragmentos visibles para el usuario, del más al menos relevante."""
        ...

    async def cerrar(self) -> None: ...


def filtro_de_seguridad(rol: Rol) -> str:
    """Filtro OData por rol. El valor sale de una lista cerrada, no del texto del usuario."""
    return f"allowed_roles/any(r: r eq '{rol.value}')"


class AzureSearchRetriever:
    def __init__(self, cliente: SearchClient, embeddings: EmbeddingsGemini, *, vecinos: int, puntaje_minimo: float) -> None:
        self._cliente = cliente
        self._embeddings = embeddings
        self._vecinos = vecinos
        self._puntaje_minimo = puntaje_minimo

    @classmethod
    def desde_settings(cls, settings: Settings) -> AzureSearchRetriever:
        cliente = SearchClient(settings.azure_search_endpoint, settings.azure_search_index, credencial_azure(settings.azure_client_id))
        return cls(
            cliente,
            EmbeddingsGemini.desde_settings(settings),
            vecinos=settings.recuperacion_candidatos,
            puntaje_minimo=settings.recuperacion_puntaje_minimo,
        )

    async def buscar(self, consulta: str, usuario: Usuario, limite: int) -> list[Fragmento]:
        resultados = await self._cliente.search(
            search_text=consulta,
            vector_queries=await self._vector(consulta),
            filter=filtro_de_seguridad(usuario.rol),
            query_type="semantic",
            semantic_configuration_name=CONFIGURACION_SEMANTICA,
            select=_CAMPOS,
            top=limite,
        )
        fragmentos = [
            Fragmento(
                id=r["id"],
                title=r["title"] or "Documento",
                content=r["content"] or "",
                doc_type=r["doc_type"],
                source_uri=r["source_uri"],
                page=r["page"],
                puntaje=float(r["@search.reranker_score"] or 0.0),
            )
            async for r in resultados
        ]
        return [f for f in fragmentos if f.puntaje >= self._puntaje_minimo]

    async def _vector(self, consulta: str) -> list[VectorQuery] | None:
        """Vector de la consulta; si el proveedor falla, la búsqueda sigue con BM25 y el semantic ranker."""
        try:
            vector = await self._embeddings.consulta(consulta)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("Embeddings no disponibles: búsqueda por palabras clave", extra={"error": type(exc).__name__})
            return None
        return [VectorizedQuery(vector=vector, k_nearest_neighbors=self._vecinos, fields="content_vector")]

    async def cerrar(self) -> None:
        await self._cliente.close()
        await self._embeddings.cerrar()


class SinBaseDeConocimiento:
    """Recuperador vacío: se usa cuando no hay un índice configurado."""

    async def buscar(self, consulta: str, usuario: Usuario, limite: int) -> list[Fragmento]:
        return []

    async def cerrar(self) -> None:
        return None


def crear_retriever(settings: Settings) -> Retriever:
    if not settings.azure_search_endpoint or settings.clave("gemini") is None:
        log.warning("Sin índice o sin clave de embeddings: el asistente responde sin base de conocimiento")
        return SinBaseDeConocimiento()
    return AzureSearchRetriever.desde_settings(settings)
