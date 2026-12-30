"""Búsqueda en Azure AI Search: permisos por rol, umbral de relevancia y funcionamiento sin embeddings."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from app.asistente.rag.retriever import AzureSearchRetriever, SinBaseDeConocimiento, crear_retriever
from app.modelos.embeddings import EmbeddingsGemini

from tests.dobles import ANALISTA, AUDITOR, crear_settings


class IndiceDePrueba:
    """Doble de ``SearchClient``: devuelve filas fijas y guarda la búsqueda recibida."""

    def __init__(self, *puntajes: float | None) -> None:
        self._puntajes = puntajes
        self.busqueda: dict[str, Any] = {}

    async def search(self, **busqueda: Any) -> AsyncIterator[dict[str, Any]]:
        self.busqueda = busqueda

        async def filas() -> AsyncIterator[dict[str, Any]]:
            for n, puntaje in enumerate(self._puntajes):
                datos = {"id": f"d{n}", "title": None, "content": "texto", "doc_type": "politica", "source_uri": None, "page": 2}
                yield {**datos, "@search.reranker_score": puntaje}

        return filas()

    async def close(self) -> None:
        return None


def _retriever(indice: IndiceDePrueba, respuesta: httpx.Response) -> AzureSearchRetriever:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: respuesta))
    embeddings = EmbeddingsGemini(http, "https://gemini.test/v1beta", "clave", "gemini-embedding-2", 2)
    return AzureSearchRetriever(indice, embeddings, vecinos=40, puntaje_minimo=1.5)  # type: ignore[arg-type]


async def test_solo_llegan_fragmentos_visibles_y_relevantes():
    indice = IndiceDePrueba(3.2, 1.5, 0.4, None)
    retriever = _retriever(indice, httpx.Response(200, json={"embeddings": [{"values": [3.0, 4.0]}]}))
    fragmentos = await retriever.buscar("plazo de un reclamo", ANALISTA, 6)
    assert [(f.id, f.title, f.puntaje) for f in fragmentos] == [("d0", "Documento", 3.2), ("d1", "Documento", 1.5)]
    assert indice.busqueda["filter"] == "allowed_roles/any(r: r eq 'analista')"
    assert indice.busqueda["query_type"] == "semantic"
    assert indice.busqueda["vector_queries"][0].vector == [0.6, 0.8]
    await retriever.cerrar()


async def test_sin_embeddings_la_busqueda_sigue_por_palabras_clave():
    indice = IndiceDePrueba(2.0)
    assert len(await _retriever(indice, httpx.Response(503)).buscar("plazo", AUDITOR, 6)) == 1
    assert indice.busqueda["vector_queries"] is None


@pytest.mark.parametrize("cambios", [{"azure_search_endpoint": ""}, {"azure_search_endpoint": "https://x.search.windows.net", "gemini_api_key": None}])
async def test_sin_indice_o_sin_clave_no_hay_base_de_conocimiento(cambios):
    retriever = crear_retriever(crear_settings(**cambios))
    assert isinstance(retriever, SinBaseDeConocimiento)
    assert await retriever.buscar("plazo", ANALISTA, 6) == []
