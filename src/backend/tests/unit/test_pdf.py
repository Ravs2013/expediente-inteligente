"""Inspección de los PDF en la recepción."""

from __future__ import annotations

from datetime import date

import pytest
from app.expedientes.pdf import PdfInvalido, inspeccionar, renderizar_paginas

from tests.documentos import crear_caso

HOY = date(2026, 12, 18)


def _pdf(clave: str, indice: int = 0) -> bytes:
    return crear_caso(clave, HOY).documentos[indice].pdf


def test_un_pdf_con_texto_se_lee_por_paginas():
    info = inspeccionar(_pdf("endoso-equivalente"))
    assert info.paginas == 5
    assert info.tiene_texto
    assert "--- Página 1 ---" in info.texto_paginado()


def test_un_escaneo_no_tiene_texto_y_se_puede_renderizar():
    escaneo = _pdf("boletas-escaneadas")
    info = inspeccionar(escaneo)
    assert info.paginas == 1
    assert not info.tiene_texto
    assert renderizar_paginas(escaneo)[0].startswith(b"\xff\xd8")  # JPEG


@pytest.mark.parametrize(
    ("datos", "codigo"),
    [
        (b"", "vacio"),
        (b"hola", "formato"),
        (_pdf("archivos-no-procesables", 0), "protegido"),
        (_pdf("archivos-no-procesables", 1), "danado"),
    ],
    ids=["vacio", "formato", "protegido", "danado"],
)
def test_archivos_que_no_se_pueden_procesar(datos, codigo):
    with pytest.raises(PdfInvalido) as error:
        inspeccionar(datos)
    assert error.value.codigo == codigo


def test_se_respeta_el_maximo_de_paginas():
    with pytest.raises(PdfInvalido) as error:
        inspeccionar(_pdf("endoso-equivalente"), max_paginas=4)
    assert error.value.codigo == "demasiado_grande"
