"""Autenticación, autorización por rol, auditoría, minimización y errores del gateway."""

from __future__ import annotations

import json
import logging

import httpx2
import pytest
from gateway.main import crear_servidor
from gateway.minimizacion import ajustar_tamano, limpiar_texto, preparar
from gateway.permisos import PERMISOS
from pydantic import ValidationError

from .conftest import CLAVE, Llamar, crear_settings


async def test_las_herramientas_son_de_solo_lectura_y_todas_tienen_permisos():
    herramientas = await crear_servidor(crear_settings()).list_tools()
    assert {h.name for h in herramientas} == set(PERMISOS)
    assert all(h.annotations.read_only_hint and not h.annotations.destructive_hint for h in herramientas)


# ------------------------------------------------------------------ autenticación
@pytest.mark.parametrize(
    ("cabecera", "estado"),
    [(None, 401), ("Bearer otra", 401), (f"Basic {CLAVE}", 401), (f"Bearer {CLAVE}", 200), ("Bearer clave-anterior", 200)],
)
async def test_solo_se_atiende_a_quien_presenta_una_clave_vigente(http: httpx2.AsyncClient, cabecera: str | None, estado: int):
    cabeceras = {"Accept": "application/json, text/event-stream", **({"Authorization": cabecera} if cabecera else {})}
    respuesta = await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=cabeceras)
    assert respuesta.status_code == estado


async def test_la_sonda_no_pide_clave(http: httpx2.AsyncClient):
    assert (await http.get("/healthz")).json() == {"estado": "ok"}


def test_sin_secretos_el_servicio_no_arranca():
    with pytest.raises(ValidationError):
        crear_settings(gateway_api_keys=" ")
    with pytest.raises(ValidationError):
        crear_settings(sal_seudonimos="")


# ------------------------------------------------------------------ autorización y auditoría
@pytest.mark.parametrize("rol", ["analista", "auditor", "administrador", None])
async def test_la_carga_del_equipo_es_solo_para_supervisores(llamar: Llamar, caplog: pytest.LogCaptureFixture, rol: str | None):
    error = (await llamar("carga_analistas", rol=rol))["error"]
    assert (error["tipo"], error["reintentable"]) == ("permiso", False)
    [registro] = [r for r in caplog.records if getattr(r, "evento", None) == "acceso_denegado"]
    assert registro.levelno == logging.WARNING
    assert registro.usuario != "ana"
    assert registro.request_id == "solicitud-1"


async def test_si_la_base_no_responde_el_error_es_transitorio(llamar: Llamar, monkeypatch: pytest.MonkeyPatch):
    async def sin_conexion(*_: object) -> None:
        raise ConnectionError("detalle interno")

    monkeypatch.setattr("gateway.datos.Lector.filas", sin_conexion)
    error = (await llamar("sla_en_riesgo"))["error"]
    assert (error["tipo"], error["reintentable"]) == ("transitorio", True)
    assert "detalle interno" not in json.dumps(error)


@pytest.mark.parametrize("argumentos", [{"expediente_id": "1 OR 1=1"}, {}])
async def test_los_parametros_se_validan(llamar: Llamar, argumentos: dict[str, str]):
    assert (await llamar("obtener_expediente", **argumentos))["error"]["tipo"] == "validacion"


# ------------------------------------------------------------------ minimización
def test_el_texto_libre_no_lleva_datos_personales():
    texto = limpiar_texto("DNI 46218739, CCI 003-120-004587219633-45, correo ana@example.com, celular 999 000 111, EXP-2026-000105")
    for dato in ("46218739", "004587219633", "ana@example.com", "999 000 111"):
        assert dato not in texto
    assert "EXP-2026-000105" in texto


def test_una_respuesta_larga_se_recorta_y_lo_dice():
    respuesta = ajustar_tamano({"items": [{"texto": "y" * 500}] * 50}, 3000)
    assert len(json.dumps(respuesta)) <= 3100
    assert respuesta["truncado"] is True
    assert preparar({"a": None, "b": 1.23456}) == {"b": 1.2346}
