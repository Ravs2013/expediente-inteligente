"""Qué datos personales ve cada rol."""

from __future__ import annotations

from typing import Any

import pytest
from app.api.presentacion import OCULTO, presentar_detalle, presentar_lista

from tests.dobles import ANALISTA, AUDITOR


@pytest.fixture
def expediente() -> dict[str, Any]:
    campo = {"valor": "46218739", "valor_original": "46218739", "evidencia": "DNI 46218739", "confianza": 0.99}
    titular = {"valor": "María Quispe", "valor_original": "María Quispe", "evidencia": "Titular María Quispe", "confianza": 0.99}
    neto = {"valor": 4450.1, "valor_original": 4450.1, "evidencia": "NETO 4,450.10", "confianza": 0.99}
    return {
        "id": "EXP-2026-000001",
        "cliente": "María Quispe",
        "dni": "46218739",
        "decision": {"titulo": "Observado", "mensaje_texto": "Estimado(a) María Quispe"},
        "reglas": [{"regla": "titular", "detalle": "María Quispe coincide"}, {"regla": "ruc", "detalle": "20601234573"}],
        "documentos": [{"id": "D1", "tipo": "boleta_pago", "ruta": "x/y.pdf", "campos": {"dni": campo, "titular": titular, "neto": neto}}],
    }


def test_el_analista_ve_los_campos_sensibles_enmascarados(expediente):
    detalle = presentar_detalle(expediente, ANALISTA)
    campos = detalle["documentos"][0]["campos"]
    assert detalle["dni_enmascarado"] == "46****39"
    assert (campos["dni"]["valor"], campos["dni"]["evidencia"], campos["dni"]["sensible"]) == ("46****39", OCULTO, True)
    assert campos["titular"]["valor"] == "María Quispe"
    assert "46218739" not in str(detalle)
    assert "ruta" not in detalle["documentos"][0]


def test_el_auditor_no_ve_nombres_ni_borradores(expediente):
    detalle = presentar_detalle(expediente, AUDITOR)
    assert "Quispe" not in str(detalle)
    assert detalle["cliente"] == "M. Q."
    assert detalle["reglas"][1]["detalle"] == "20601234573"
    assert presentar_lista([{"cliente": "María Quispe"}], AUDITOR) == [{"cliente": "M. Q."}]


def test_la_presentacion_no_modifica_el_original(expediente):
    presentar_detalle(expediente, AUDITOR)
    assert expediente["documentos"][0]["campos"]["dni"]["valor"] == "46218739"
