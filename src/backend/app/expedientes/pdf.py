"""Inspección de los PDF en la recepción: integridad, protección, páginas y capa de texto.

La recepción rechaza de inmediato lo que nunca podrá procesarse, con un mensaje claro y antes de llamar a los modelos.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import pypdfium2 as pdfium
from pypdf import PdfReader
from pypdf.errors import PyPdfError

MIN_CARACTERES_POR_PAGINA = 40  # por debajo, la página se considera una imagen escaneada
MAX_CARACTERES_TEXTO = 30_000
CALIDAD_JPEG = 82
ANCHO_IMAGEN_PX = 1400


class PdfInvalido(ValueError):
    """El archivo no puede procesarse."""

    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


@dataclass(frozen=True)
class InfoPdf:
    """Resultado de inspeccionar un PDF."""

    sha256: str
    bytes: int
    textos: tuple[str, ...]  # texto de cada página

    @property
    def paginas(self) -> int:
        return len(self.textos)

    @property
    def caracteres(self) -> int:
        return sum(len(t) for t in self.textos)

    @property
    def tiene_texto(self) -> bool:
        """``True`` si al menos la mitad de las páginas tiene una capa de texto utilizable."""
        con_texto = sum(len(t) >= MIN_CARACTERES_POR_PAGINA for t in self.textos)
        return con_texto * 2 >= len(self.textos)

    def texto_paginado(self) -> str:
        """Texto con marcas de página, recortado al máximo que se envía a un modelo."""
        partes, total = [], 0
        for numero, texto in enumerate(self.textos, start=1):
            bloque = f"--- Página {numero} ---\n{texto}\n"
            if total + len(bloque) > MAX_CARACTERES_TEXTO:
                partes.append(f"--- Texto recortado: faltan las páginas {numero} a {self.paginas} ---")
                break
            partes.append(bloque)
            total += len(bloque)
        return "\n".join(partes)


def inspeccionar(datos: bytes, *, max_paginas: int | None = None) -> InfoPdf:
    """Valida el PDF y extrae el texto de cada página. Lanza ``PdfInvalido`` si no puede procesarse."""
    if not datos:
        raise PdfInvalido("vacio", "El archivo está vacío.")
    if not datos.lstrip()[:5].startswith(b"%PDF"):
        raise PdfInvalido("formato", "El archivo no es un PDF.")
    try:
        lector = PdfReader(io.BytesIO(datos))
        if lector.is_encrypted and not lector.decrypt(""):
            raise PdfInvalido("protegido", "El PDF está protegido con contraseña. Solicita al cliente una copia sin contraseña.")
        paginas = len(lector.pages)
        if max_paginas is not None and paginas > max_paginas:
            raise PdfInvalido("demasiado_grande", f"El PDF tiene {paginas} páginas; el máximo por documento es {max_paginas}.")
        textos = tuple((pagina.extract_text() or "").strip() for pagina in lector.pages)
    except PdfInvalido:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError) as exc:
        raise PdfInvalido("danado", "El PDF está dañado o incompleto y no se puede abrir.") from exc
    if not textos:
        raise PdfInvalido("danado", "El PDF no tiene páginas.")
    return InfoPdf(hashlib.sha256(datos).hexdigest(), len(datos), textos)


def renderizar_paginas(datos: bytes, *, max_paginas: int = 3) -> list[bytes]:
    """JPEG de las primeras páginas, para un modelo de visión."""
    imagenes: list[bytes] = []
    with pdfium.PdfDocument(datos) as documento:
        for indice in range(min(max_paginas, len(documento))):
            pagina = documento[indice]
            escala = ANCHO_IMAGEN_PX / max(1.0, pagina.get_width())
            destino = io.BytesIO()
            pagina.render(scale=escala).to_pil().convert("RGB").save(destino, format="JPEG", quality=CALIDAD_JPEG)
            imagenes.append(destino.getvalue())
    return imagenes
