"""Lectura de documentos, fragmentos, vectores y carga incremental del índice."""

from __future__ import annotations

import functools
import io
import json
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from docx import Document
from ingesta.config import Settings
from ingesta.embeddings import Embeddings, ErrorTransitorio, normalizar
from ingesta.fragmentos import fragmentar
from ingesta.fuentes import CarpetaLocal, ContenedorBlob
from ingesta.indexador import Indexador
from ingesta.indice import definir_indice
from ingesta.modelos import ROLES, ROLES_OPERATIVOS, Documento, Seccion
from ingesta.texto import DocumentoSinTexto, extraer_secciones
from reportlab.pdfgen.canvas import Canvas

from ingesta import __main__ as tarea


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, azure_search_endpoint="https://x.search.windows.net", gemini_api_key="clave", embedding_dimensiones=2, embedding_lote=2)


# ------------------------------------------------------------------ base de conocimiento incluida
async def test_la_base_incluida_es_valida(settings: Settings):
    documentos = [d async for d in CarpetaLocal(settings.carpeta_conocimiento).documentos()]
    assert len(documentos) == 8
    assert {d.tipo for d in documentos} == {"politica", "normativa", "manual"}
    assert all(d.uri for d in documentos if d.tipo == "normativa"), "la normativa enlaza su fuente oficial"
    texto = "\n".join(s.texto for d in documentos for s in d.secciones)
    assert "15 días hábiles" in texto
    assert not re.search(r"(?<![\d-])\d{8}(?![\d-])", texto), "no debe tener números con forma de DNI"


# ------------------------------------------------------------------ texto
def _pdf(*paginas: str) -> bytes:
    salida = io.BytesIO()
    lienzo = Canvas(salida)
    for texto in paginas:
        lienzo.drawString(72, 720, texto)
        lienzo.showPage()
    lienzo.save()
    return salida.getvalue()


def _word() -> bytes:
    documento, salida = Document(), io.BytesIO()
    documento.add_heading("Política de atención", level=1)
    documento.add_paragraph("Los expedientes se atienden por orden de llegada.")
    tabla = documento.add_table(rows=2, cols=2)
    for celda, texto in zip((c for fila in tabla.rows for c in fila.cells), ("Proceso", "Plazo", "Reclamo", "15 días"), strict=True):
        celda.text = texto
    documento.save(salida)
    return salida.getvalue()


def test_un_pdf_conserva_sus_paginas():
    assert [(s.pagina, s.texto.strip()) for s in extraer_secciones("guia.pdf", _pdf("Primera", "Segunda"))] == [(1, "Primera"), (2, "Segunda")]


def test_un_word_se_convierte_a_markdown():
    [seccion] = extraer_secciones("Politica.DOCX", _word())
    assert seccion.texto.startswith("# Política de atención\n\nLos expedientes")
    assert "| Proceso | Plazo |\n| --- | --- |\n| Reclamo | 15 días |" in seccion.texto


@pytest.mark.parametrize(("nombre", "datos"), [("laminas.pptx", b"x"), ("vacio.txt", b"  "), ("escaneo.pdf", _pdf(""))])
def test_un_archivo_sin_texto_se_informa(nombre: str, datos: bytes):
    with pytest.raises(DocumentoSinTexto):
        extraer_secciones(nombre, datos)


# ------------------------------------------------------------------ fragmentos
def test_los_fragmentos_respetan_las_secciones_y_llevan_su_contexto():
    plazo = "Se responde en 15 días hábiles. " * 60
    texto = f"# Reclamos\nIntroducción al reglamento vigente.\n\n## Plazo\n{plazo}\n\n## Ampliación\nSe comunica dentro del plazo."
    documento = Documento("d", "Reclamos", "normativa", (Seccion(texto, pagina=3),))
    fragmentos = fragmentar(documento, caracteres=600, solape=80)
    assert [f.orden for f in fragmentos] == list(range(len(fragmentos)))
    assert len({f.id for f in fragmentos}) == len(fragmentos) > 3
    assert fragmentos[1].contenido.startswith("[Reclamos > Plazo]\n")
    assert "Plazo" not in fragmentos[-1].contenido
    assert {f.pagina for f in fragmentos} == {3}


# ------------------------------------------------------------------ vectores
def _embeddings(*respuestas: httpx.Response) -> tuple[Embeddings, list[httpx.Request]]:
    recibidas: list[httpx.Request] = []
    pendientes = list(respuestas)

    def responder(solicitud: httpx.Request) -> httpx.Response:
        recibidas.append(solicitud)
        return pendientes.pop(0) if pendientes else _vectores(solicitud)

    http = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    return Embeddings(http, "https://gemini.test/v1beta/", "clave", "gemini-embedding-2", 2), recibidas


def _vectores(solicitud: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"embeddings": [{"values": [3.0, 4.0, 9.0]}] * len(json.loads(solicitud.content)["requests"])})


async def test_los_documentos_se_vectorizan_con_el_formato_del_modelo():
    embeddings, recibidas = _embeddings()
    assert await embeddings.documentos("Reclamos", ["uno", "dos"]) == [[0.6, 0.8]] * 2
    assert recibidas[0].url.path == "/v1beta/models/gemini-embedding-2:batchEmbedContents"
    solicitudes = json.loads(recibidas[0].content)["requests"]
    assert [s["content"]["parts"][0]["text"] for s in solicitudes] == ["title: Reclamos | text: uno", "title: Reclamos | text: dos"]
    assert solicitudes[0]["outputDimensionality"] == 2


async def test_la_cuota_por_minuto_se_reintenta_y_una_clave_rechazada_no(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(Embeddings.documentos.retry, "sleep", _sin_espera)
    embeddings, recibidas = _embeddings(httpx.Response(429), httpx.Response(503))
    await embeddings.documentos("t", ["uno"])
    assert len(recibidas) == 3
    embeddings, recibidas = _embeddings(httpx.Response(401))
    with pytest.raises(httpx.HTTPStatusError):
        await embeddings.documentos("t", ["uno"])
    assert len(recibidas) == 1
    embeddings, _ = _embeddings(*[httpx.Response(429)] * 6)
    with pytest.raises(ErrorTransitorio):
        await embeddings.documentos("t", ["uno"])


async def _sin_espera(_: float) -> None:
    return None


def test_un_vector_corto_es_un_error():
    with pytest.raises(ValueError, match="dimensiones"):
        normalizar([1.0], 2)


# ------------------------------------------------------------------ índice
def test_el_indice_admite_los_filtros_que_usan_la_api_y_la_ingesta():
    indice = definir_indice("conocimiento", 1536)
    campos = {c.name: c for c in indice.fields}
    assert all(campos[c].filterable for c in ("parent_id", "allowed_roles", "chunk_index"))
    assert campos["content_vector"].vector_search_dimensions == 1536
    assert indice.semantic_search.default_configuration_name == "default"


class IndiceEnMemoria:
    """Doble de ``SearchClient`` y ``SearchIndexClient``: interpreta los dos filtros que usa el indexador."""

    def __init__(self) -> None:
        self.filas: dict[str, dict[str, Any]] = {}
        self.definicion: Any = None

    async def __aenter__(self) -> IndiceEnMemoria:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def create_or_update_index(self, definicion: Any) -> None:
        self.definicion = definicion

    async def search(self, *, filter: str, **_: Any) -> AsyncIterator[dict[str, Any]]:
        valores = [v.replace("''", "'") for v in re.findall(r"'((?:[^']|'')*)'", filter)]
        if " eq '" in filter:
            filas = [f for f in self.filas.values() if f["parent_id"] == valores[0]]
        else:
            filas = [f for f in self.filas.values() if valores[0] <= f["parent_id"] < valores[1] and f["chunk_index"] == 0]

        async def recorrer() -> AsyncIterator[dict[str, Any]]:
            for fila in filas:
                yield fila

        return recorrer()

    async def merge_or_upload_documents(self, filas: list[dict[str, Any]]) -> None:
        self.filas.update({f["id"]: f for f in filas})

    async def delete_documents(self, claves: list[dict[str, str]]) -> None:
        for clave in claves:
            del self.filas[clave["id"]]


class FuenteFija:
    prefijo = "local:"

    def __init__(self, *documentos: Documento) -> None:
        self._documentos = documentos

    async def documentos(self) -> AsyncIterator[Documento]:
        for documento in self._documentos:
            yield documento


async def test_la_carga_es_incremental(settings: Settings):
    indice, (embeddings, recibidas) = IndiceEnMemoria(), _embeddings()
    indexador = Indexador(indice, embeddings, settings)
    largo = Documento("local:a", "Guía d'atención", "manual", (Seccion("\n\n".join(f"## Parte {n}\nContenido suficiente de la parte {n}." for n in range(5))),))
    otro = Documento("local:b", "Otro", "manual", (Seccion("Un documento breve pero suficiente."),))

    resumen = await indexador.sincronizar(FuenteFija(largo, otro))
    assert (resumen.indexados, resumen.fragmentos, len(indice.filas)) == (2, 6, 6)
    assert len(recibidas) == 4  # lotes de dos fragmentos
    assert (await indexador.sincronizar(FuenteFija(largo, otro))).sin_cambios == 2

    corto = replace(largo, secciones=(Seccion("## Parte 0\nContenido suficiente de la parte 0."),))
    resumen = await indexador.sincronizar(FuenteFija(corto))
    assert (resumen.indexados, resumen.eliminados, len(indice.filas)) == (1, 1, 1)
    restringido = replace(corto, roles=ROLES_OPERATIVOS)
    assert (await indexador.sincronizar(FuenteFija(restringido))).indexados == 1
    assert next(iter(indice.filas.values()))["allowed_roles"] == ["supervisor", "analista"]


async def test_un_documento_con_error_no_detiene_la_carga(settings: Settings):
    embeddings, _ = _embeddings(httpx.Response(400))
    documentos = [Documento(f"local:{n}", "Título", "manual", (Seccion("Contenido suficiente para un fragmento."),)) for n in "ab"]
    resumen = await Indexador(IndiceEnMemoria(), embeddings, settings).sincronizar(FuenteFija(*documentos))
    assert (resumen.errores, resumen.indexados) == (1, 1)


# ------------------------------------------------------------------ Blob Storage
class ContenedorDePrueba:
    url = "https://cuenta.blob.core.windows.net/conocimiento"

    def __init__(self, archivos: dict[str, tuple[bytes, dict[str, str]]]) -> None:
        self._archivos = archivos

    async def list_blobs(self, **_: Any) -> AsyncIterator[SimpleNamespace]:
        for nombre, (_datos, metadatos) in self._archivos.items():
            yield SimpleNamespace(name=nombre, metadata=metadatos, last_modified=datetime(2026, 12, 1, tzinfo=UTC))

    async def download_blob(self, nombre: str) -> SimpleNamespace:
        async def readall() -> bytes:
            return self._archivos[nombre][0]

        return SimpleNamespace(readall=readall)


async def test_la_carpeta_del_blob_define_quien_lo_consulta():
    contenedor = ContenedorDePrueba(
        {
            "normativa/reglamento_de_reclamos.pdf": (_pdf("Texto"), {}),
            "interno/manual.md": (b"Texto", {}),
            "politicas/tasas.txt": (b"Texto", {"titulo": "Tasas", "roles": "supervisor, invitado", "fecha": "2026-01-15"}),
            "suelto.md": (b"Texto", {"roles": "todos"}),
            "normativa/laminas.pptx": (b"x", {}),
        }
    )
    documentos = [d async for d in ContenedorBlob(contenedor).documentos()]
    assert [(d.titulo, d.tipo, d.roles) for d in documentos] == [
        ("reglamento de reclamos", "normativa", ROLES),
        ("manual", "interno", ROLES_OPERATIVOS),
        ("Tasas", "politica", ("supervisor",)),
        ("suelto", "documento", ROLES_OPERATIVOS),
    ]
    assert (documentos[0].fecha, documentos[2].fecha) == ("2026-12-01", "2026-01-15")


# ------------------------------------------------------------------ línea de comandos
@pytest.mark.parametrize(("estado", "codigo"), [(200, 0), (401, 1)])
def test_la_tarea_carga_la_base_incluida_y_termina_con_un_codigo(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], estado: int, codigo: int
):
    indice = IndiceEnMemoria()
    transporte = httpx.MockTransport(lambda solicitud: _vectores(solicitud) if estado == 200 else httpx.Response(estado))
    monkeypatch.setattr(tarea, "get_settings", lambda: settings)
    monkeypatch.setattr(tarea, "SearchClient", lambda *_: indice)
    monkeypatch.setattr(tarea, "SearchIndexClient", lambda *_: indice)
    monkeypatch.setattr(tarea.httpx, "AsyncClient", functools.partial(httpx.AsyncClient, transport=transporte))
    monkeypatch.setattr("sys.argv", ["ingesta"])
    assert tarea.main() == codigo
    assert indice.definicion.name == "conocimiento-consumo"
    resumen = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert (resumen["fuente"], resumen["indexados"], resumen["errores"]) == (("local", 8, 0) if codigo == 0 else ("local", 0, 8))
