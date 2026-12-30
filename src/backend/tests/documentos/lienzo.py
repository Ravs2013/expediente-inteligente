"""Dibujo de páginas A4 con ReportLab."""

from __future__ import annotations

import io
from typing import Any

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

ANCHO, ALTO = A4
TINTA, GRIS, LINEA, SUAVE, MARCA = (HexColor(c) for c in ("#1D2433", "#5E6678", "#B9C0CC", "#EEF1F5", "#E4E7ED"))
FIRMA = HexColor("#3B4A6B")
MARCA_DE_AGUA = "DOCUMENTO DE PRUEBA, DATOS SINTÉTICOS"
PIE = "Documento sintético para probar la extracción de datos. Personas, entidades y números son inventados."


class Lienzo:
    """Páginas A4 con marca de agua y pie que identifican el documento como sintético."""

    def __init__(self, titulo: str) -> None:
        self.buf = io.BytesIO()
        self.c = Canvas(self.buf, pagesize=A4, invariant=1)  # sin fechas internas: mismo PDF, mismo SHA-256
        self.c.setTitle(titulo)
        self.c.setAuthor("Documento de prueba")
        self._marca()

    def _marca(self) -> None:
        c = self.c
        c.saveState()
        c.setFillColor(MARCA)
        c.setFont("Helvetica-Bold", 30)
        c.translate(ANCHO / 2, ALTO / 2)
        c.rotate(32)
        for dy in (-300, 0, 300):
            c.drawCentredString(0, dy, MARCA_DE_AGUA)
        c.restoreState()

    def texto(self, x: float, y: float, s: str, tam: float = 9, fuente: str = "Helvetica", color: Any = None, derecha: bool = False) -> float:
        self.c.setFont(fuente, tam)
        self.c.setFillColor(color or TINTA)
        ancho = stringWidth(s, fuente, tam)
        self.c.drawString(x - ancho if derecha else x, y, s)
        return ancho

    def centrado(self, xc: float, y: float, s: str, tam: float = 10, fuente: str = "Helvetica-Bold", color: Any = None) -> None:
        self.texto(xc - stringWidth(s, fuente, tam) / 2, y, s, tam, fuente, color)

    def par(self, x: float, y: float, etiqueta: str, valor: str, ancho_etiqueta: float = 118, tam: float = 9) -> None:
        self.texto(x, y, etiqueta, tam, color=GRIS)
        self.texto(x + ancho_etiqueta, y, valor, tam, "Helvetica-Bold")

    def linea(self, x1: float, y1: float, x2: float, y2: float, color: Any = None, grosor: float = 0.6) -> None:
        self.c.setStrokeColor(color or LINEA)
        self.c.setLineWidth(grosor)
        self.c.line(x1, y1, x2, y2)

    def caja(self, x: float, y: float, w: float, h: float, relleno: Any = None, borde: Any = None) -> None:
        self.c.setStrokeColor(borde or LINEA)
        self.c.setLineWidth(0.6)
        if relleno is not None:
            self.c.setFillColor(relleno)
        self.c.rect(x, y, w, h, stroke=1, fill=1 if relleno is not None else 0)

    def firma(self, xc: float, y: float, texto: str, rotulo: str) -> None:
        self.c.setFont("Helvetica-Oblique", 11)
        self.c.setFillColor(FIRMA)
        self.c.drawCentredString(xc, y + 6, texto)
        self.linea(xc - 80, y, xc + 80, y, TINTA)
        self.c.setFont("Helvetica", 8)
        self.c.setFillColor(GRIS)
        self.c.drawCentredString(xc, y - 12, rotulo)

    def pie(self, pagina: int | None = None, total: int | None = None) -> None:
        self.linea(40, 46, ANCHO - 40, 46)
        self.texto(40, 34, PIE, 6.8, color=GRIS)
        if pagina and total:
            self.texto(ANCHO - 40, 34, f"Página {pagina} de {total}", 6.8, color=GRIS, derecha=True)

    def nueva_pagina(self, pagina: int, total: int) -> None:
        self.pie(pagina, total)
        self.c.showPage()
        self._marca()

    def cerrar(self, pagina: int | None = None, total: int | None = None) -> bytes:
        self.pie(pagina, total)
        self.c.showPage()
        self.c.save()
        return self.buf.getvalue()
