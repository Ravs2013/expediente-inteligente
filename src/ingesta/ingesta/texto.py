"""Texto de los documentos: Markdown, texto plano, PDF con capa de texto y Word."""

from __future__ import annotations

import io
from collections.abc import Iterator

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from .modelos import Seccion

MAX_NIVEL_TITULO = 6


class DocumentoSinTexto(ValueError):
    """El formato no está admitido o el archivo no tiene texto (por ejemplo, un escaneo)."""


def extraer_secciones(nombre: str, datos: bytes) -> tuple[Seccion, ...]:
    """Secciones con texto de un archivo, según su extensión."""
    match nombre.lower().rsplit(".", 1)[-1]:
        case "md" | "txt":
            secciones = [Seccion(datos.decode("utf-8", errors="replace"))]
        case "pdf":
            secciones = [Seccion(pagina.extract_text() or "", n) for n, pagina in enumerate(PdfReader(io.BytesIO(datos)).pages, start=1)]
        case "docx":
            secciones = [Seccion("\n\n".join(_bloques_de_word(datos)))]
        case extension:
            raise DocumentoSinTexto(f"formato .{extension} no admitido")
    con_texto = tuple(s for s in secciones if s.texto.strip())
    if not con_texto:
        raise DocumentoSinTexto("no tiene texto")
    return con_texto


def _bloques_de_word(datos: bytes) -> Iterator[str]:
    """Párrafos y tablas en Markdown, en el orden del documento."""
    for bloque in Document(io.BytesIO(datos)).iter_inner_content():
        if isinstance(bloque, Paragraph) and bloque.text.strip():
            yield _parrafo(bloque)
        elif isinstance(bloque, Table):
            yield _tabla(bloque)


def _parrafo(parrafo: Paragraph) -> str:
    estilo = (parrafo.style.name or "").lower() if parrafo.style is not None else ""
    if not estilo.startswith(("heading", "título", "title")):
        return parrafo.text.strip()
    nivel = next((int(c) for c in estilo if c.isdigit()), 1)
    return f"{'#' * min(max(nivel, 1), MAX_NIVEL_TITULO)} {parrafo.text.strip()}"


def _tabla(tabla: Table) -> str:
    filas = [[celda.text.replace("|", "/").replace("\n", " ").strip() for celda in fila.cells] for fila in tabla.rows]
    lineas = [f"| {' | '.join(fila)} |" for fila in filas]
    if lineas:
        lineas.insert(1, "|" + " --- |" * len(filas[0]))
    return "\n".join(lineas)
