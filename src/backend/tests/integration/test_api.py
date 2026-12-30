"""API HTTP completa: sesión, permisos, expedientes, documentos, asistente y sondas."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

import httpx
import pytest
from app.asistente.graph.schemas import RouteDecision
from app.asistente.repositorio import ConversacionesPostgres
from app.asistente.servicio import ServicioChat
from app.expedientes.servicio import ServicioExpedientes
from app.expedientes.valores import hoy_lima
from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver

from tests.dobles import Asistente
from tests.documentos import crear_caso

from .acciones import atender_siguiente, interrumpir_cola

CLAVE_INICIAL = "clave temporal inicial"


def _formulario(clave: str) -> dict[str, Any]:
    """Cuerpo multipart con el que la web app ingresa un caso."""
    caso = crear_caso(clave, hoy_lima())
    datos = {"proceso": caso.proceso, "canal": caso.canal, "region": caso.region, "cliente": caso.cliente, "dni": caso.dni, **caso.solicitud}
    archivos = [("archivos", (d.nombre, d.pdf, "application/pdf")) for d in caso.documentos]
    return {"data": {k: str(v) for k, v in datos.items()}, "files": archivos}


def _eventos(texto: str) -> list[tuple[str, dict[str, Any]]]:
    """Eventos de una respuesta ``text/event-stream``, sin los comentarios que mantienen viva la conexión."""
    bloques = [b.splitlines() for b in texto.split("\n\n") if b.startswith("event:")]
    return [(evento.removeprefix("event: "), json.loads(datos.removeprefix("data: "))) for evento, datos in bloques]


@pytest.fixture
async def expediente(analista: httpx.AsyncClient, servicio: ServicioExpedientes) -> str:
    """Expediente ingresado por la API y procesado."""
    respuesta = await analista.post("/v1/expedientes", **_formulario("compra-deuda-completa"))
    assert respuesta.status_code == 201, respuesta.text
    await atender_siguiente(servicio)
    return respuesta.json()["id"]


# ------------------------------------------------------------------ sesión y permisos
async def test_la_clave_inicial_solo_sirve_para_cambiarla(anonimo: httpx.AsyncClient):
    sesion = (await anonimo.post("/v1/sesion", json={"usuario": "supervisor", "clave": CLAVE_INICIAL})).json()
    assert sesion["usuario"]["clave_temporal"] is True
    cabeceras = {"Authorization": f"Bearer {sesion['token']}"}
    assert (await anonimo.get("/v1/expedientes", headers=cabeceras)).status_code == 403

    cambio = await anonimo.post("/v1/sesion/clave", json={"actual": CLAVE_INICIAL, "nueva": "una frase larga y segura"}, headers=cabeceras)
    assert cambio.status_code == 200
    assert (await anonimo.get("/v1/sesion", headers=cabeceras)).status_code == 401  # la sesión anterior ya no vale
    nuevas = {"Authorization": f"Bearer {cambio.json()['token']}"}
    assert (await anonimo.get("/v1/expedientes", headers=nuevas)).status_code == 200


async def test_sin_sesion_no_hay_acceso(anonimo: httpx.AsyncClient):
    for ruta in ("/v1/catalogos", "/v1/expedientes", "/v1/indicadores", "/v1/plataforma", "/v1/cuentas"):
        assert (await anonimo.get(ruta)).status_code == 401, ruta
    rechazo = await anonimo.post("/v1/sesion", json={"usuario": "supervisor", "clave": "incorrecta"})
    assert (rechazo.status_code, rechazo.json()["detail"]) == (401, "Usuario o contraseña incorrectos")


async def test_solo_un_supervisor_administra_cuentas(analista: httpx.AsyncClient, supervisor: httpx.AsyncClient):
    nueva = {"usuario": "luis.paz", "nombre": "Luis Paz", "rol": "analista", "equipo": "Reclamos"}
    assert (await analista.post("/v1/cuentas", json=nueva)).status_code == 403
    creada = await supervisor.post("/v1/cuentas", json=nueva)
    assert creada.status_code == 201
    assert creada.json()["clave_temporal"]
    assert (await supervisor.post("/v1/cuentas", json=nueva)).status_code == 409

    cambio = {"nombre": "Luis Paz", "rol": "auditor", "equipo": None, "activo": False}
    assert (await supervisor.put("/v1/cuentas/luis.paz", json=cambio)).json()["cuenta"]["activo"] is False
    assert (await supervisor.put("/v1/cuentas/nadie", json=cambio)).status_code == 404
    assert (await supervisor.post("/v1/cuentas/luis.paz/clave")).json()["clave_temporal"]
    assert "clave_hash" not in (await supervisor.get("/v1/cuentas")).text


# ------------------------------------------------------------------ expedientes
async def test_el_analista_revisa_y_decide_un_expediente(analista: httpx.AsyncClient, expediente: str):
    detalle = (await analista.get(f"/v1/expedientes/{expediente}")).json()
    assert detalle["estado"] == "listo"
    assert detalle["dni_enmascarado"] == "46****39"
    assert "46218739" not in json.dumps(detalle)

    dni = await analista.post(f"/v1/expedientes/{expediente}/revelar", params={"campo": "dni"})
    assert dni.json() == {"valor": "46218739"}
    documento = detalle["documentos"][0]["id"]
    original = await analista.get(f"/v1/documentos/{documento}/pdf")
    assert original.content.startswith(b"%PDF")
    assert original.headers["cache-control"] == "private, no-store"

    decision = {"accion": "enviar_evaluacion", "nota": "Conforme", "segundos_revision": 75}
    cerrado = (await analista.post(f"/v1/expedientes/{expediente}/decision", json=decision)).json()
    assert cerrado["estado"] == "cerrado"
    assert [a["accion"] for a in cerrado["acciones"]] == ["crear", "revelar_dato", "ver_documento", "decidir"]
    assert (await analista.post(f"/v1/expedientes/{expediente}/decision", json=decision)).status_code == 409
    assert (await analista.post(f"/v1/expedientes/{expediente}/reabrir")).status_code == 403


async def test_la_linea_de_tiempo_se_transmite_en_vivo(analista: httpx.AsyncClient, expediente: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.api.expedientes.ESPERA_FINAL_S", 0)
    eventos = _eventos((await analista.get(f"/v1/expedientes/{expediente}/eventos")).text)
    assert eventos[0][0] == "evento"
    assert [e for e, _ in eventos[-2:]] == ["estado", "fin"]
    etapas = [datos["etapa"] for tipo, datos in eventos if tipo == "evento"]
    assert list(dict.fromkeys(etapas)) == ["recepcion", "clasificacion", "extraccion", "validacion", "decision", "registro"]
    desde = max(datos["id"] for tipo, datos in eventos if tipo == "evento")
    resto = _eventos((await analista.get(f"/v1/expedientes/{expediente}/eventos", params={"desde": desde})).text)
    assert [e for e, _ in resto] == ["estado", "fin"]


async def test_el_auditor_lee_sin_ver_datos_personales(auditor: httpx.AsyncClient, expediente: str):
    [fila] = (await auditor.get("/v1/expedientes")).json()["expedientes"]
    assert fila["cliente"] == "M. F. Q. R."
    detalle = (await auditor.get(f"/v1/expedientes/{expediente}")).json()
    assert "Quispe" not in json.dumps(detalle, ensure_ascii=False)
    documento = detalle["documentos"][0]["id"]
    prohibidas = [
        auditor.get(f"/v1/documentos/{documento}/pdf"),
        auditor.post(f"/v1/expedientes/{expediente}/revelar", params={"campo": "dni"}),
        auditor.post(f"/v1/expedientes/{expediente}/decision", json={"accion": "reasignar"}),
        auditor.post("/v1/expedientes", **_formulario("reclamo-cargos")),
        auditor.put(f"/v1/documentos/{documento}/campos/neto", json={"valor": 1}),
    ]
    assert [(await p).status_code for p in prohibidas] == [403] * len(prohibidas)


async def test_corregir_un_campo_devuelve_el_expediente_recalculado(analista: httpx.AsyncClient, expediente: str):
    documento = (await analista.get(f"/v1/expedientes/{expediente}")).json()["documentos"][0]["id"]
    respuesta = await analista.put(f"/v1/documentos/{documento}/campos/neto", json={"valor": 9000.0, "motivo": "Error de lectura"})
    corregido = respuesta.json()
    assert corregido["documentos"][0]["campos"]["neto"]["valor_original"] != 9000.0
    assert corregido["estado"] == "observado"  # el neto corregido no cuadra con ingresos menos descuentos
    assert (await analista.put(f"/v1/documentos/{documento}/campos/otro", json={"valor": 1})).status_code == 404
    assert (await analista.put(f"/v1/documentos/{documento}/tipo", json={"tipo": "pasaporte"})).status_code == 422


@pytest.mark.parametrize(
    ("cambios", "estado"),
    [({"proceso": "hipoteca"}, 422), ({"dni": "12"}, 422), ({"monto": "-5"}, 422), ({"tarjeta": "12a4"}, 422)],
)
async def test_un_ingreso_invalido_se_rechaza(analista: httpx.AsyncClient, cambios: dict[str, str], estado: int):
    formulario = _formulario("reclamo-cargos")
    formulario["data"].update(cambios)
    assert (await analista.post("/v1/expedientes", **formulario)).status_code == estado
    assert (await analista.get("/v1/expedientes")).json() == {"expedientes": []}


async def test_si_la_cola_no_responde_no_queda_un_expediente_detenido(aplicacion: FastAPI, analista: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch):
    interrumpir_cola(monkeypatch, aplicacion.state.servicios.expedientes.cola)
    respuesta = await analista.post("/v1/expedientes", **_formulario("reclamo-cargos"))
    assert (respuesta.status_code, respuesta.json()["detail"]) == (503, "El almacenamiento no responde. Vuelve a intentarlo en unos minutos.")
    assert (await analista.get("/v1/expedientes")).json() == {"expedientes": []}


async def test_un_expediente_inexistente(analista: httpx.AsyncClient):
    for respuesta in (
        await analista.get("/v1/expedientes/EXP-2026-999999"),
        await analista.get("/v1/expedientes/EXP-2026-999999/eventos"),
        await analista.post("/v1/expedientes/EXP-2026-999999/reintentar"),
        await analista.get("/v1/documentos/DOC-0/pdf"),
    ):
        assert respuesta.status_code == 404


# ------------------------------------------------------------------ asistente
async def test_sin_claves_de_modelos_el_asistente_lo_informa(analista: httpx.AsyncClient):
    respuesta = await analista.post("/v1/chat/invoke", json={"message": "hola"})
    assert respuesta.status_code == 503
    assert "clave" in respuesta.json()["detail"]


async def test_conversacion_por_http(aplicacion: FastAPI, analista: httpx.AsyncClient, auditor: httpx.AsyncClient):
    servicios = aplicacion.state.servicios
    asistente = Asistente(RouteDecision(intent="indicadores", standalone_question="¿Cuántos expedientes hay?"))
    chat = ServicioChat(asistente.deps, ConversacionesPostgres(servicios.pool), InMemorySaver(), sal="sal")
    aplicacion.state.servicios = replace(servicios, chat=chat)

    respuesta = await analista.post("/v1/chat", json={"message": "¿Cuántos expedientes hay?"})
    assert respuesta.headers["content-type"].startswith("text/event-stream")
    eventos = dict(_eventos(respuesta.text))
    assert list(eventos) == ["start", "status", "token", "citations", "done"]
    turno, hilo = eventos["done"]["turn_id"], eventos["done"]["thread_id"]

    assert (await analista.post("/v1/feedback", json={"turn_id": turno, "rating": 1})).status_code == 204
    assert (await auditor.post("/v1/feedback", json={"turn_id": turno, "rating": -1})).status_code == 404
    assert len((await analista.get(f"/v1/threads/{hilo}/messages")).json()["messages"]) == 2
    assert (await auditor.get(f"/v1/threads/{hilo}/messages")).status_code == 403
    assert (await analista.delete(f"/v1/threads/{hilo}")).status_code == 204
    assert (await analista.delete(f"/v1/threads/{hilo}")).status_code == 404


# ------------------------------------------------------------------ plataforma
async def test_indicadores_y_estado_de_la_plataforma(supervisor: httpx.AsyncClient, expediente: str):
    indicadores = (await supervisor.get("/v1/indicadores", params={"dias": 7})).json()
    assert indicadores["dias"] == 7
    assert sum(p["expedientes"] for p in indicadores["procesos"]) == 1
    plataforma = (await supervisor.get("/v1/plataforma")).json()
    assert {c["clave"]: c["estado"] for c in plataforma["componentes"]} == {
        "postgres": "disponible",
        "cola": "disponible",
        "gateway": "no_disponible",
        "asistente": "sin_configurar",
        "busqueda": "sin_configurar",
    }
    resumen = (await supervisor.get("/v1/expedientes/resumen")).json()
    assert (resumen["por_estado"], resumen["en_cola"]) == ({"listo": 1}, 0)
    assert len((await supervisor.get("/v1/catalogos")).json()["etapas"]) == 6


async def test_sondas_y_cabeceras_de_seguridad(anonimo: httpx.AsyncClient):
    assert (await anonimo.get("/healthz")).json() == {"estado": "ok"}
    listo = await anonimo.get("/readyz", headers={"X-Request-Id": "abc"})
    assert listo.status_code == 200
    assert listo.headers["x-request-id"] == "abc"
    assert "default-src 'self'" in listo.headers["content-security-policy"]
    assert listo.headers["x-frame-options"] == "DENY"


async def test_la_web_app_se_sirve_completa_y_solo_ejecuta_codigo_propio(anonimo: httpx.AsyncClient):
    inicio = await anonimo.get("/")
    assert inicio.status_code == 200
    assert "unsafe" not in inicio.headers["content-security-policy"]
    recursos = re.findall(r'(?:src|href)="(/web/[^"]+)"', inicio.text)
    assert "/web/js/main.js" in recursos
    for ruta in recursos:
        respuesta = await anonimo.get(ruta)
        assert (respuesta.status_code, respuesta.headers["cache-control"]) == (200, "no-cache"), ruta
    assert (await anonimo.get("/web/%2e%2e/package.json")).status_code == 404
