"""Arranque de la telemetría."""

import subprocess
import sys

ARRANQUE = """
import logging
from gateway.observabilidad import configurar_observabilidad
conexion = "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=http://127.0.0.1:1/;LiveEndpoint=http://127.0.0.1:1/"
configurar_observabilidad("INFO", conexion, "expediente-gateway")
logging.getLogger("expediente.prueba").info("telemetría lista")
"""


def test_la_telemetria_arranca_con_una_cadena_de_conexion():
    """En un proceso aparte: OpenTelemetry fija proveedores globales. Detecta versiones incompatibles de sus paquetes."""
    proceso = subprocess.run([sys.executable, "-c", ARRANQUE], capture_output=True, text=True, timeout=120, check=False)
    assert proceso.returncode == 0, proceso.stderr
    assert "telemetría lista" in proceso.stdout
