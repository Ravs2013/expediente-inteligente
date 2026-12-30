"""Registros JSON y arranque de la telemetría."""

from __future__ import annotations

import json
import logging
import subprocess
import sys

from app.observabilidad import FormatoJson, request_id_actual

ARRANQUE = """
import logging
from app.observabilidad import configurar_observabilidad, crear_trazador_langchain, enviar_pendientes
conexion = "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=http://127.0.0.1:1/;LiveEndpoint=http://127.0.0.1:1/"
configurar_observabilidad("INFO", conexion, "expediente-api")
assert crear_trazador_langchain(conexion, contenido=False)
logging.getLogger("expediente.prueba").info("telemetría lista")
enviar_pendientes(100)
"""


def test_cada_registro_es_un_json_con_la_solicitud_y_los_campos_extra():
    marca = request_id_actual.set("abc123")
    try:
        registro = logging.makeLogRecord(
            {"name": "expediente.x", "levelname": "INFO", "msg": "Procesado: %s", "args": ("ok",), "expediente": "EXP-2026-000001"}
        )
        datos = json.loads(FormatoJson().format(registro))
    finally:
        request_id_actual.reset(marca)
    assert datos.pop("ts")
    assert datos == {"nivel": "INFO", "logger": "expediente.x", "mensaje": "Procesado: ok", "request_id": "abc123", "expediente": "EXP-2026-000001"}


def test_la_excepcion_queda_en_el_registro():
    try:
        raise ValueError("dato inválido")
    except ValueError:
        registro = logging.makeLogRecord({"msg": "falló", "exc_info": sys.exc_info()})
    assert "ValueError: dato inválido" in json.loads(FormatoJson().format(registro))["excepcion"]


def test_la_telemetria_arranca_con_una_cadena_de_conexion():
    """En un proceso aparte: OpenTelemetry fija proveedores globales. Detecta versiones incompatibles de sus paquetes."""
    proceso = subprocess.run([sys.executable, "-c", ARRANQUE], capture_output=True, text=True, timeout=120, check=False)
    assert proceso.returncode == 0, proceso.stderr
    assert "telemetría lista" in proceso.stdout
