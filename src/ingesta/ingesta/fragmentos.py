"""División de un documento en fragmentos.

Se divide primero por encabezados, para no mezclar secciones, y las secciones largas se parten con solape. Cada fragmento
empieza con el título del documento y la ruta de sus encabezados: así conserva su contexto al recuperarse solo.
"""

from __future__ import annotations

import hashlib

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from .modelos import Documento, Fragmento

MINIMO_CARACTERES = 30
_ENCABEZADOS = [("#", "h1"), ("##", "h2"), ("###", "h3")]
_SEPARADORES = ["\n\n", "\n", ". ", "; ", ", ", " ", ""]


def fragmentar(documento: Documento, *, caracteres: int, solape: int) -> list[Fragmento]:
    por_encabezado = MarkdownHeaderTextSplitter(headers_to_split_on=_ENCABEZADOS, strip_headers=False)
    por_tamano = RecursiveCharacterTextSplitter(chunk_size=caracteres, chunk_overlap=solape, separators=_SEPARADORES)
    fragmentos: list[Fragmento] = []
    for seccion in documento.secciones:
        for bloque in por_encabezado.split_text(seccion.texto):
            contexto = _contexto(documento.titulo, [bloque.metadata[clave] for _, clave in _ENCABEZADOS if clave in bloque.metadata])
            for parte in por_tamano.split_text(bloque.page_content):
                if len(parte.strip()) < MINIMO_CARACTERES:
                    continue
                orden = len(fragmentos)
                fragmentos.append(Fragmento(_id(documento.id, orden), f"[{contexto}]\n{parte.strip()}", orden, seccion.pagina))
    return fragmentos


def _contexto(titulo: str, encabezados: list[str]) -> str:
    return " > ".join([titulo, *(e for e in encabezados if e != titulo)])


def _id(documento_id: str, orden: int) -> str:
    """Identificador estable: al volver a indexar un documento, sus fragmentos se reemplazan."""
    return hashlib.sha256(f"{documento_id}#{orden}".encode()).hexdigest()[:40]
