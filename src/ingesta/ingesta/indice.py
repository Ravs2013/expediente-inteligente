"""Definición del índice de Azure AI Search.

- Analizador ``es.microsoft``, con lematización en español, para la búsqueda por palabras clave.
- Vectores con HNSW y cuantización escalar int8: cerca de la cuarta parte de la memoria, con repuntuación exacta.
- Sin vectorizador integrado: los vectores los calculan la ingesta y la API, así el servicio de búsqueda no necesita claves
  del proveedor de modelos.
- ``allowed_roles`` permite filtrar cada consulta por el rol del usuario.
- Configuración semántica ``default`` para reordenar los resultados.
"""

from __future__ import annotations

from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    HnswParameters,
    LexicalAnalyzerName,
    RescoringOptions,
    ScalarQuantizationCompression,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    VectorSearch,
    VectorSearchProfile,
)

TEXTO = SearchFieldDataType.String
FECHA = SearchFieldDataType.DateTimeOffset
ENTERO = SearchFieldDataType.Int32
ESPANOL = LexicalAnalyzerName.ES_MICROSOFT


def definir_indice(nombre: str, dimensiones: int) -> SearchIndex:
    return SearchIndex(name=nombre, fields=_campos(dimensiones), vector_search=_busqueda_vectorial(), semantic_search=_busqueda_semantica())


def _campos(dimensiones: int) -> list[SearchField]:
    return [
        SearchField(name="id", type=TEXTO, key=True),
        SearchField(name="parent_id", type=TEXTO, filterable=True),
        SearchField(name="title", type=TEXTO, searchable=True, analyzer_name=ESPANOL),
        SearchField(name="content", type=TEXTO, searchable=True, analyzer_name=ESPANOL),
        SearchField(
            name="content_vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            stored=False,
            vector_search_dimensions=dimensiones,
            vector_search_profile_name="perfil",
        ),
        SearchField(name="doc_type", type=TEXTO, filterable=True, facetable=True),
        SearchField(name="allowed_roles", type=SearchFieldDataType.Collection(TEXTO), filterable=True),
        SearchField(name="fecha", type=FECHA, filterable=True, sortable=True),
        SearchField(name="source_uri", type=TEXTO),
        SearchField(name="page", type=ENTERO),
        SearchField(name="chunk_index", type=ENTERO, filterable=True),
        SearchField(name="content_hash", type=TEXTO, filterable=True),
        SearchField(name="ingested_at", type=FECHA, filterable=True, sortable=True),
    ]


def _busqueda_vectorial() -> VectorSearch:
    return VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw", parameters=HnswParameters(m=4, ef_construction=400, ef_search=500, metric="cosine"))],
        compressions=[
            ScalarQuantizationCompression(
                compression_name="int8",
                rescoring_options=RescoringOptions(enable_rescoring=True, default_oversampling=4.0, rescore_storage_method="preserveOriginals"),
            )
        ],
        profiles=[VectorSearchProfile(name="perfil", algorithm_configuration_name="hnsw", compression_name="int8")],
    )


def _busqueda_semantica() -> SemanticSearch:
    campos = SemanticPrioritizedFields(
        title_field=SemanticField(field_name="title"),
        content_fields=[SemanticField(field_name="content")],
        keywords_fields=[SemanticField(field_name="doc_type")],
    )
    return SemanticSearch(default_configuration_name="default", configurations=[SemanticConfiguration(name="default", prioritized_fields=campos)])
