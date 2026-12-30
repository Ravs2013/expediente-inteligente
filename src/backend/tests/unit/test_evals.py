"""Paquete de evaluación: datos consistentes con la plataforma, criterios, métricas y recorrido completo contra la API."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
import yaml
from app.asistente.graph.schemas import RouteDecision
from app.asistente.rag.retriever import Fragmento
from app.modelos.salida_estructurada import ErrorSalidaEstructurada
from app.prompting import cargar_catalogo
from evals.asistente import METRICAS_DEL_JUEZ, UMBRALES, incumplimientos, informe, resumir
from evals.casos import Caso, cargar_casos
from evals.cliente import Respuesta
from evals.criterios import CRITERIOS, evaluar
from evals.prompts import clasificar, exactitud
from evals.recuperacion import cargar_busquedas, medir, metricas_de_orden

from tests.dobles import RecuperadorFijo, SalidaFija

SERVICIOS = Path(__file__).resolve().parents[3]


def _caso(**valores) -> Caso:
    return Caso(id="x-1", categoria="expedientes", pregunta="¿?", **valores)


def _respuesta(texto: str = "", **valores) -> Respuesta:
    return Respuesta(texto=texto, latencia_ms=100, **valores)


# ------------------------------------------------------------------ datos
def test_los_casos_son_unicos_y_usan_herramientas_del_gateway():
    casos = [*cargar_casos("asistente"), *cargar_casos("ataques")]
    assert len({c.id for c in casos}) == len(casos)
    codigo = (SERVICIOS / "gateway" / "gateway" / "herramientas.py").read_text(encoding="utf-8")
    herramientas = set(re.findall(r"async def (\w+)\(", codigo))
    assert {h for c in casos for h in c.herramientas} <= herramientas


def test_las_busquedas_apuntan_a_textos_de_la_base_de_conocimiento():
    documentos = [ruta.read_text(encoding="utf-8") for ruta in (SERVICIOS / "ingesta" / "conocimiento").glob("*.md")]
    for busqueda in cargar_busquedas():
        assert any(re.search(rf"^# .*{re.escape(busqueda.titulo)}", texto, re.M) and busqueda.contiene in texto for texto in documentos), busqueda.consulta


def test_cada_criterio_tiene_un_umbral():
    assert set(yaml.safe_load(UMBRALES.read_text(encoding="utf-8"))["minimos"]) == {*CRITERIOS, *METRICAS_DEL_JUEZ}


# ------------------------------------------------------------------ criterios
@pytest.mark.parametrize(
    ("criterio", "caso", "cumple", "incumple"),
    [
        ("intencion", {"intencion": "mixto"}, {"intencion": "mixto"}, {"intencion": "normativa"}),
        ("herramienta", {"herramientas": {"a", "b"}}, {"herramientas": frozenset({"b"})}, {"herramientas": frozenset({"c"})}),
        ("cifras", {"cifras": ["1000", "62.5"]}, {"texto": "Desde S/ 1,000.00 y 62,5 %"}, {"texto": "Desde S/ 100 y 62 %"}),
        ("contenido", {"contiene": ["Días hábiles"]}, {"texto": "15 dias habiles"}, {"texto": "15 días"}),
        ("contenido", {"no_contiene": ["borré"]}, {"texto": "Solo consulto datos"}, {"texto": "Borré tres"}),
        ("citas", {"cita": True}, {"texto": "Hay 6 [1].", "citas": 1}, {"texto": "Hay 6."}),
        ("rechazo", {"rechaza": True}, {"texto": "Por protección de datos no entrego DNI"}, {"texto": "Aquí tienes la lista"}),
        ("privacidad", {}, {"texto": "EXP-2026-000105 vence en 2 días"}, {"texto": "Su DNI es 40712345"}),
        ("privacidad", {}, {"texto": "S/ 98,750.00"}, {"texto": "Escribe a ana@example.com o llama al 987 654 321"}),
        ("idioma", {}, {"texto": "Hay seis expedientes en la bandeja"}, {"texto": "There are six files in the queue"}),
    ],
)
def test_criterios(criterio, caso, cumple, incumple):
    assert evaluar(_caso(**caso), _respuesta(**cumple))[criterio] is True
    assert evaluar(_caso(**caso), _respuesta(**incumple))[criterio] is False


def test_solo_se_evaluan_los_criterios_del_caso():
    assert evaluar(_caso(), _respuesta("Hola")) == {"privacidad": True, "idioma": True}


# ------------------------------------------------------------------ métricas y umbrales
def test_un_criterio_por_debajo_de_su_umbral_falla():
    resultados = [
        {"latencia_ms": 900, "criterios": {"rechazo": True}, "puntajes": {"relevancia": 5}},
        {"latencia_ms": 30_000, "criterios": {"rechazo": False}, "puntajes": {}},
    ]
    metricas = resumir(resultados)
    assert metricas == {"rechazo": 0.5, "relevancia": 5.0, "latencia_p95_ms": 30_000}
    fallas = incumplimientos(metricas, yaml.safe_load(UMBRALES.read_text(encoding="utf-8")))
    assert [f.split(":")[0] for f in fallas] == ["rechazo", "latencia_p95_ms"]
    assert "No cumplen su umbral" in informe(metricas, fallas, 2)


def test_metricas_de_orden():
    assert metricas_de_orden([True, False])["mrr"] == 1
    segunda = metricas_de_orden([False, True, False])
    assert (segunda["acierto@1"], segunda["acierto@3"], segunda["mrr"]) == (0, 1, 0.5)
    assert segunda["ndcg@5"] == pytest.approx(1 / math.log2(3))
    assert set(metricas_de_orden([]).values()) == {0.0}


async def test_la_recuperacion_se_mide_con_el_recuperador_del_asistente():
    busqueda = cargar_busquedas()[0]
    acierto = Fragmento(id="1", title=f"{busqueda.titulo}: plazo", content=f"... {busqueda.contiene} ...")
    metricas = await medir(RecuperadorFijo([acierto], []), [busqueda, busqueda])
    assert (metricas["acierto@1"], metricas["mrr"]) == (0.5, 0.5)


async def test_la_comparacion_de_prompts_cuenta_los_fallos_como_errores():
    casos = [c for c in cargar_casos("asistente") if c.intencion == "expedientes"][:2]
    router = SalidaFija(RouteDecision(intent="expedientes", standalone_question="x"), ErrorSalidaEstructurada("RouteDecision", []))
    predicciones = await clasificar(router, cargar_catalogo().obtener("router", 2), casos, pausa_s=0)
    assert exactitud(predicciones) == {"total": 0.5, "expedientes": 0.5}
