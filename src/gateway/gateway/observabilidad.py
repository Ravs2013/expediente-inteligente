"""Registros JSON por salida estándar y, en Azure, exportación a Application Insights."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

_ATRIBUTOS_ESTANDAR = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "color_message"}
_REGISTRADORES_RUIDOSOS = ("httpx", "httpx2", "azure.core.pipeline.policies.http_logging_policy", "azure.identity", "mcp", "uvicorn.access")


class FormatoJson(logging.Formatter):
    """Un objeto JSON por registro, con los campos de ``extra``."""

    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
            **{k: v for k, v in record.__dict__.items() if k not in _ATRIBUTOS_ESTANDAR},
        }
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_observabilidad(nivel: str, connection_string: str | None, servicio: str) -> None:
    salida = logging.StreamHandler(sys.stdout)
    salida.setFormatter(FormatoJson())
    raiz = logging.getLogger()
    raiz.handlers[:] = [salida]
    raiz.setLevel(nivel)
    for nombre in _REGISTRADORES_RUIDOSOS:
        logging.getLogger(nombre).setLevel(logging.WARNING)
    servidor = logging.getLogger("uvicorn")  # instala su propio formato antes de crear la aplicación
    servidor.handlers.clear()
    servidor.propagate = True
    if not connection_string:
        return
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.sdk.resources import Resource

    configure_azure_monitor(connection_string=connection_string, logger_name="expediente", resource=Resource.create({"service.name": servicio}))
