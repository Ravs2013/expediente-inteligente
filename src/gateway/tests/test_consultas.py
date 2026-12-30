"""Herramientas sobre PostgreSQL, con el esquema y las vistas de la API."""

from __future__ import annotations

import json

import pytest
from gateway.config import Settings

from .conftest import Llamar

pytestmark = pytest.mark.integracion


@pytest.fixture
def settings(base_de_datos: Settings) -> Settings:
    return base_de_datos


async def test_buscar_filtra_y_no_expone_datos_personales(llamar: Llamar):
    respuesta = await llamar("buscar_expedientes")
    assert respuesta["total"] == 2
    assert [e["id"] for e in respuesta["items"]] == ["EXP-2026-000002", "EXP-2026-000001"]
    assert respuesta["items"][0]["cliente_iniciales"] == "A. T."
    texto = json.dumps(respuesta, ensure_ascii=False)
    assert not any(dato in texto for dato in ("72459183", "Torres", "Quispe"))
    assert (await llamar("buscar_expedientes", estado="cerrado", proceso="compra_deuda"))["total"] == 1
    assert (await llamar("buscar_expedientes", solo_sla_en_riesgo=True))["items"][0]["id"] == "EXP-2026-000002"
    assert (await llamar("buscar_expedientes", hasta="2020-01-01"))["items"] == []


async def test_el_detalle_ordena_las_reglas_por_gravedad(llamar: Llamar):
    detalle = await llamar("obtener_expediente", expediente_id="EXP-2026-000002")
    assert [r["estado"] for r in detalle["reglas"]] == ["falla", "ok"]
    texto = json.dumps(detalle, ensure_ascii=False)
    assert "ana.torres@example.com" not in texto
    assert "Ana Torres" not in texto
    assert "un documento verificado" in texto  # el nombre del archivo también se omite


async def test_un_expediente_inexistente_sugiere_buscar(llamar: Llamar):
    for herramienta in ("obtener_expediente", "historial_expediente"):
        error = (await llamar(herramienta, expediente_id="EXP-2026-999999"))["error"]
        assert error["tipo"] == "no_encontrado"
        assert "buscar_expedientes" in error["sugerencia"]


async def test_indicadores(llamar: Llamar):
    grupos = {g["grupo"]: g for g in (await llamar("estadisticas_expedientes"))["grupos"]}
    assert (grupos["Compra de deuda"]["tasa_directo"], grupos["Compra de deuda"]["minutos_revision"]) == (1, 4)
    assert (grupos["Reclamo"]["expedientes"], grupos["Reclamo"]["tasa_directo"]) == (1, 0)
    por_mes = await llamar("estadisticas_expedientes", agrupar_por="mes", proceso="reclamo")
    assert sum(g["expedientes"] for g in por_mes["grupos"]) == 1

    rendimiento = await llamar("rendimiento_pipeline")
    assert rendimiento["etapas"] == [{"etapa": "Extracción", "ejecuciones": 2, "duracion_media_s": 1.5, "tasa_respaldo": 0.5, "tasa_error": 0}]
    assert {(p["proveedor"], p["tipo_error"]) for p in rendimiento["llamadas_por_proveedor"]} == {("Gemini", "servidor"), ("Groq", "ninguno")}
    assert (await llamar("reglas_fallidas"))["items"][0]["ejemplos"] == ["EXP-2026-000002"]


async def test_seguimiento_del_equipo_y_del_plazo(llamar: Llamar):
    [fila] = (await llamar("carga_analistas", rol="supervisor"))["items"]
    assert (fila["analista"], fila["expedientes"], fila["sla_en_riesgo"]) == ("Ana Analista", 1, 1)
    [urgente] = (await llamar("sla_en_riesgo", horas=6))["items"]
    assert 4 < urgente["horas_restantes"] <= 5
    eventos = (await llamar("historial_expediente", expediente_id="EXP-2026-000002"))["eventos"]
    assert [e["etapa"] for e in eventos] == ["recepcion", "extraccion"]


async def test_la_segunda_consulta_igual_sale_de_la_cache(llamar: Llamar, caplog: pytest.LogCaptureFixture):
    caplog.set_level("INFO", logger="expediente.auditoria")
    await llamar("reglas_fallidas")
    await llamar("reglas_fallidas")
    llamadas = [r for r in caplog.records if getattr(r, "evento", None) == "llamada_herramienta"]
    assert [r.en_cache for r in llamadas] == [False, True]
    assert {r.resultado for r in llamadas} == {"ok"}
