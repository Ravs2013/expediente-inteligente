"""Referencias a modelos, diferencias entre Gemini y Groq, embeddings y salida estructurada."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from app.asistente.graph.schemas import GradeResult, GroundednessVerdict, RewrittenQuery, RouteDecision
from app.modelos.chat import FIRMA_OMITIR_VALIDACION, crear_cadena, esfuerzo_compatible
from app.modelos.embeddings import EmbeddingsGemini, normalizar_vector
from app.modelos.precios import estimar
from app.modelos.referencia import ModeloRef, leer_modelo, modelos_con_clave
from app.modelos.resiliencia import Politica, configurar
from app.modelos.salida_estructurada import ErrorSalidaEstructurada, SalidaEstructurada, esquema_para_proveedor, extraer_datos
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from tests.dobles import completar, crear_chat, crear_settings

GEMINI, GROQ = ModeloRef("gemini", "gemini-3.5-flash-lite"), ModeloRef("groq", "openai/gpt-oss-20b")


@pytest.fixture(autouse=True)
def _sin_esperas():
    configurar(Politica(espera_inicial_s=0, espera_maxima_s=0.01))


# ------------------------------------------------------------------ configuración
def test_leer_modelo():
    assert leer_modelo(" GROQ:openai/gpt-oss-20b ") == GROQ
    assert leer_modelo("ninguno") is None
    assert leer_modelo(None) is None
    for invalido in ("gemini-3.5-flash-lite", "azure:gpt", "groq:"):
        with pytest.raises(ValueError, match="roveedor"):
            leer_modelo(invalido)


def test_solo_se_usan_los_modelos_con_clave():
    sin_gemini = crear_settings(gemini_api_key="sin-configurar")
    assert modelos_con_clave(sin_gemini, str(GEMINI), str(GROQ), str(GROQ)) == [GROQ]
    assert [m.proveedor for m in crear_cadena(crear_settings(), str(GEMINI), str(GROQ), "low")] == ["gemini", "groq"]
    with pytest.raises(ValueError, match="clave"):
        crear_cadena(crear_settings(gemini_api_key=None), str(GEMINI), None, "low")


def test_nivel_de_razonamiento_por_familia():
    assert esfuerzo_compatible(GEMINI, "minimal") == "minimal"
    assert esfuerzo_compatible(GROQ, "minimal") == "low"
    assert esfuerzo_compatible(ModeloRef("groq", "llama-3.3-70b-versatile"), "low") is None


def test_costo_segun_los_precios_configurados(monkeypatch):
    from app.modelos import precios

    monkeypatch.setenv("PRECIOS_MODELOS_JSON", '{"m": {"entrada": 1.0, "salida": 2.0}}')
    precios._precios.cache_clear()
    consumo = estimar({"m": {"input_tokens": 1_000_000, "output_tokens": 500_000}, "gratuito": {"input_tokens": 10, "output_tokens": 0}})
    precios._precios.cache_clear()
    assert (consumo.tokens_entrada, consumo.costo_usd) == (1_000_010, 2.0)


# ------------------------------------------------------------------ chat
@tool
def sumar(a: int, b: int) -> int:
    """Suma dos números enteros."""
    return a + b


def _llamada_a_sumar(**extra: Any) -> dict[str, Any]:
    llamada = {"id": "c1", "type": "function", "function": {"name": "sumar", "arguments": '{"a": 2, "b": 3}'}, **extra}
    return {"content": None, "tool_calls": [llamada]}


async def test_gemini_recibe_de_vuelta_la_firma_de_pensamiento():
    enviados: list[dict[str, Any]] = []

    def responder(solicitud: httpx.Request) -> httpx.Response:
        enviados.append(json.loads(solicitud.content))
        if len(enviados) == 1:
            return completar(_llamada_a_sumar(extra_content={"google": {"thought_signature": "firma"}}))
        return completar({"content": "La suma es 5."})

    agente = create_agent(crear_chat("gemini", responder), tools=[sumar], name="agente")
    salida = await agente.ainvoke({"messages": [HumanMessage("¿Cuánto es 2 + 3?")]})
    assert salida["messages"][-1].content == "La suma es 5."
    asistente = next(m for m in enviados[1]["messages"] if m["role"] == "assistant")
    assert asistente["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "firma"}}
    assert all("name" not in m for cuerpo in enviados for m in cuerpo["messages"])
    assert "max_tokens" in enviados[1]


@pytest.mark.parametrize(("proveedor", "firma"), [("gemini", {"google": {"thought_signature": FIRMA_OMITIR_VALIDACION}}), ("groq", None)])
def test_una_llamada_del_respaldo_omite_la_validacion_solo_en_gemini(proveedor, firma):
    historial = [
        HumanMessage("pregunta"),
        AIMessage("", tool_calls=[{"id": "g1", "name": "sumar", "args": {"a": 1, "b": 1}}], name="agente"),
        ToolMessage("2", tool_call_id="g1", name="sumar"),
    ]
    mensajes = crear_chat(proveedor, lambda _: completar({}))._get_request_payload(historial)["messages"]
    assert mensajes[1]["tool_calls"][0].get("extra_content") == firma
    assert all("name" not in m for m in mensajes)


# ------------------------------------------------------------------ embeddings
async def test_embeddings_con_el_formato_de_consulta_y_la_dimension_del_indice():
    recibidas: list[httpx.Request] = []

    def responder(solicitud: httpx.Request) -> httpx.Response:
        recibidas.append(solicitud)
        return httpx.Response(200, json={"embeddings": [{"values": [0.0, 3.0, 4.0, 9.0]}]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    embeddings = EmbeddingsGemini(http, "https://g.test/v1beta", "clave", "gemini-embedding-2", 3)
    assert await embeddings.consulta("plazo de un reclamo") == [0.0, 0.6, 0.8]
    assert recibidas[0].url.path == "/v1beta/models/gemini-embedding-2:batchEmbedContents"
    solicitud = json.loads(recibidas[0].content)["requests"][0]
    assert solicitud["content"]["parts"][0]["text"] == "task: search result | query: plazo de un reclamo"
    assert solicitud["outputDimensionality"] == 3


def test_un_vector_mas_corto_que_el_indice_es_un_error():
    with pytest.raises(ValueError, match="dimensiones"):
        normalizar_vector([1.0], 2)


# ------------------------------------------------------------------ salida estructurada
class Clasificacion(BaseModel):
    """Clasificación de prueba."""

    intent: str
    confianza: int = Field(ge=1, le=5)


class ConIds(BaseModel):
    """Ids elegidos entre los entregados."""

    ids: list[str]

    @field_validator("ids")
    @classmethod
    def _conocidos(cls, ids: list[str], info: ValidationInfo) -> list[str]:
        permitidos = (info.context or {})["permitidos"]
        if any(i not in permitidos for i in ids):
            raise ValueError(f"usa solo ids de la lista: {sorted(permitidos)}")
        return ids


def _funcion(nombre: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    return {"content": None, "tool_calls": [{"id": "t1", "type": "function", "function": {"name": nombre, "arguments": json.dumps(argumentos)}}]}


def _claves(nodo: object) -> set[str]:
    if isinstance(nodo, dict):
        return set(nodo).union(*(_claves(v) for v in nodo.values()))
    return set().union(*(_claves(v) for v in nodo)) if isinstance(nodo, list) else set()


def test_el_esquema_enviado_no_tiene_referencias_ni_palabras_sin_soporte():
    estricto = esquema_para_proveedor(RouteDecision, estricto=True)
    assert not _claves(estricto) & {"$ref", "$defs", "title", "default", "pattern", "minimum"}
    assert estricto["additionalProperties"] is False
    assert set(estricto["required"]) == set(estricto["properties"])
    assert esquema_para_proveedor(RouteDecision, estricto=False)["required"] == ["intent", "standalone_question"]


def test_se_leen_bloques_de_codigo_y_se_explica_un_json_invalido():
    assert extraer_datos(AIMessage('```json\n{"confianza": 2}\n```'))[1:] == ({"confianza": 2}, None)
    assert "no es JSON válido" in (extraer_datos(AIMessage("texto"))[2] or "")
    assert "vacía" in (extraer_datos(AIMessage(""))[2] or "")


async def test_gemini_recibe_un_esquema_y_groq_una_funcion_forzada():
    enviados: dict[str, dict[str, Any]] = {}

    def gemini(solicitud: httpx.Request) -> httpx.Response:
        enviados["gemini"] = json.loads(solicitud.content)
        return completar({"content": '{"intent": "normativa", "confianza": 4}'})

    def groq(solicitud: httpx.Request) -> httpx.Response:
        enviados["groq"] = json.loads(solicitud.content)
        return completar(_funcion("Clasificacion", {"intent": "indicadores", "confianza": 5}))

    assert (await SalidaEstructurada([crear_chat("gemini", gemini)], Clasificacion).ainvoke("x")).intent == "normativa"
    assert (await SalidaEstructurada([crear_chat("groq", groq)], Clasificacion).ainvoke("x")).intent == "indicadores"
    assert enviados["gemini"]["response_format"]["json_schema"]["strict"] is True
    assert enviados["groq"]["tool_choice"]["function"]["name"] == "Clasificacion"


async def test_una_salida_invalida_se_repara_con_los_errores_de_validacion():
    enviados: list[dict[str, Any]] = []

    def groq(solicitud: httpx.Request) -> httpx.Response:
        enviados.append(json.loads(solicitud.content))
        return completar(_funcion("ConIds", {"ids": ["doc-9"] if len(enviados) == 1 else ["doc-1"]}))

    salida = await SalidaEstructurada([crear_chat("groq", groq)], ConIds).ainvoke("elige", contexto={"permitidos": {"doc-1"}})
    assert salida.ids == ["doc-1"]
    assert "usa solo ids de la lista" in enviados[1]["messages"][-1]["content"]


async def test_sin_salida_valida_responde_el_siguiente_modelo():
    def invalida(_: httpx.Request) -> httpx.Response:
        return completar(_funcion("Clasificacion", {"intent": "x", "confianza": 9}))

    def valida(_: httpx.Request) -> httpx.Response:
        return completar({"content": '{"intent": "mixto", "confianza": 3}'})

    cadena = [crear_chat("groq", invalida), crear_chat("gemini", valida)]
    assert (await SalidaEstructurada(cadena, Clasificacion).ainvoke("x")).intent == "mixto"
    with pytest.raises(ErrorSalidaEstructurada, match="confianza") as error:
        await SalidaEstructurada(cadena[:1], Clasificacion).ainvoke("x")
    assert not error.value.sin_respuesta


async def test_se_distingue_que_ningun_proveedor_haya_respondido():
    cadena = [crear_chat("gemini", lambda _: httpx.Response(401)), crear_chat("groq", lambda _: httpx.Response(401))]
    with pytest.raises(ErrorSalidaEstructurada, match="autenticacion") as error:
        await SalidaEstructurada(cadena, Clasificacion).ainvoke("x")
    assert error.value.sin_respuesta


def test_reglas_de_los_contratos_del_grafo():
    with pytest.raises(ValueError, match="clarification_question"):
        RouteDecision(intent="indicadores", standalone_question="x", needs_clarification=True)
    entidades = {"expediente_id": "EXP-2026-000105", "proceso": "COMPRA_DEUDA", "estado": "aprobado", "fecha_desde": "ayer"}
    pistas = RouteDecision.model_validate({"intent": "expedientes", "standalone_question": "x", "entities": entidades}).entities
    assert (pistas.expediente_id, pistas.proceso, pistas.estado, pistas.fecha_desde) == ("EXP-2026-000105", "compra_deuda", None, None)
    with pytest.raises(ValueError, match="no están entre los fragmentos"):
        GradeResult.model_validate({"relevant_ids": ["d7"]}, context={"ids_permitidos": {"d1"}})
    with pytest.raises(ValueError, match="igual a la anterior"):
        RewrittenQuery.model_validate({"query": " Plazo  legal "}, context={"anterior": "plazo legal"})
    with pytest.raises(ValueError, match="unsupported_claims"):
        GroundednessVerdict(grounded=False, score=2)
