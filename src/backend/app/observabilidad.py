"""Observabilidad: registros JSON, trazas de OpenTelemetry y métricas de negocio en Application Insights."""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from opentelemetry import metrics, trace
from opentelemetry._logs import get_logger_provider

request_id_actual: ContextVar[str] = ContextVar("request_id", default="-")

_ATRIBUTOS_ESTANDAR = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "color_message"}
_REGISTRADORES_RUIDOSOS = (
    "httpx",
    "httpx2",
    "httpcore",
    "azure.core.pipeline.policies.http_logging_policy",
    "azure.identity",
    "mcp",
    "openai",
    "uvicorn.access",
)


class FormatoJson(logging.Formatter):
    """Un objeto JSON por registro, con el id de la solicitud y los campos de ``extra``."""

    def format(self, record: logging.LogRecord) -> str:
        datos: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
            "request_id": request_id_actual.get(),
        }
        datos.update({k: v for k, v in record.__dict__.items() if k not in _ATRIBUTOS_ESTANDAR})
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_observabilidad(nivel: str, connection_string: str | None, servicio: str) -> None:
    """Registros JSON por salida estándar y, con cadena de conexión, exportación a Application Insights."""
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

    configure_azure_monitor(
        connection_string=connection_string,
        logger_name="expediente",
        enable_live_metrics=True,
        resource=Resource.create({"service.name": servicio}),
    )


def enviar_pendientes(timeout_ms: int = 15_000) -> None:
    """Envía la telemetría pendiente. Necesario en tareas que terminan en segundos."""
    for proveedor in (metrics.get_meter_provider(), trace.get_tracer_provider(), get_logger_provider()):
        if enviar := getattr(proveedor, "force_flush", None):
            enviar(timeout_ms)


def crear_trazador_langchain(connection_string: str | None, *, contenido: bool) -> Any | None:
    """Trazas GenAI de LangGraph (convenciones ``gen_ai.*``), visibles en Application Insights > Agents."""
    if not connection_string:
        return None
    from langchain_azure_ai.callbacks.tracers import AzureAIOpenTelemetryTracer

    return AzureAIOpenTelemetryTracer(
        connection_string=connection_string,
        enable_content_recording=contenido,
        name="asistente-expedientes",
        agent_id="asistente-expedientes",
        trace_all_langgraph_nodes=True,
        auto_configure_azure_monitor=False,
    )


class Metricas:
    """Métricas de negocio. Sin Azure Monitor configurado, OpenTelemetry las descarta."""

    def __init__(self) -> None:
        medidor = metrics.get_meter("expediente")
        self.turnos = medidor.create_counter("expediente.asistente.turnos", description="Turnos de chat atendidos")
        self.latencia = medidor.create_histogram("expediente.asistente.latencia_ms", unit="ms", description="Latencia total de un turno")
        self.tokens = medidor.create_counter("expediente.asistente.tokens", description="Tokens consumidos por modelo y tipo")
        self.costo = medidor.create_counter("expediente.asistente.costo_usd", unit="USD", description="Costo estimado de los modelos")
        self.fundamentacion = medidor.create_histogram("expediente.asistente.fundamentacion", description="Puntaje 1-5 del verificador")
        self.valoraciones = medidor.create_counter("expediente.asistente.valoraciones", description="Valoraciones de los usuarios")
        self.evaluacion = medidor.create_histogram("expediente.asistente.evaluacion", description="Puntajes de la evaluación en línea")
        self.herramientas = medidor.create_counter("expediente.asistente.herramientas", description="Llamadas a herramientas MCP")
        self.fragmentos = medidor.create_histogram("expediente.asistente.fragmentos", description="Fragmentos útiles por búsqueda")
        self.contexto_recortado = medidor.create_counter(
            "expediente.asistente.contexto_recortado", description="Fuentes recortadas o descartadas por presupuesto de tokens"
        )
        self.bloqueos = medidor.create_counter("expediente.guardrails.bloqueos", description="Bloqueos por motivo")
        self.saneamientos = medidor.create_counter("expediente.guardrails.saneamientos", description="Correcciones a la respuesta")
        self.salida_estructurada = medidor.create_counter(
            "expediente.modelos.salida_estructurada", description="Reparaciones, respaldos y fallos de salidas estructuradas"
        )


METRICAS = Metricas()
