"""Variantes de archivo que la recepción debe reconocer: escaneo, contraseña y descarga incompleta."""

from __future__ import annotations

import io
import random

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .lienzo import A4, ALTO, ANCHO


def escanear(pdf: bytes, *, semilla: int = 7) -> bytes:
    """Convierte el PDF en un escaneo: imagen ligeramente girada, con grano y sin capa de texto."""
    rnd = random.Random(semilla)  # noqa: S311 - ruido reproducible, no criptográfico
    doc = pdfium.PdfDocument(pdf)
    pagina = doc[0]
    img = pagina.render(scale=1.6).to_pil().convert("L")
    doc.close()
    img = img.rotate(rnd.uniform(-1.2, 1.2), resample=Image.BICUBIC, expand=False, fillcolor=245)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    pix = img.load()
    w, h = img.size
    for _ in range(w * h // 60):
        x, y = rnd.randrange(w), rnd.randrange(h)
        pix[x, y] = max(0, min(255, pix[x, y] + rnd.randint(-40, 25)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=62)
    salida = io.BytesIO()
    lienzo = Canvas(salida, pagesize=A4, invariant=1)
    lienzo.setTitle("Escaneo")
    lienzo.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, width=ANCHO, height=ALTO)
    lienzo.showPage()
    lienzo.save()
    return salida.getvalue()


def proteger(pdf: bytes, clave: str = "cliente2026") -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    w.encrypt(user_password=clave, owner_password=clave + "-propietario", algorithm="AES-128")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def danar(pdf: bytes) -> bytes:
    """Simula una descarga interrumpida: se conserva la cabecera y se corta el resto."""
    return pdf[: max(400, len(pdf) // 5)] + b"\n%% descarga interrumpida"
