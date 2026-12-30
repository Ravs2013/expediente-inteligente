"""Servidor MCP por HTTP.

Ejecución local, con los servicios de ``compose.yaml``: ``uvicorn --factory gateway.main:app --port 8080``. En Azure solo
tiene ingreso interno.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.lifespan import lifespan
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .config import Settings, get_settings
from .consultas import Consultas
from .datos import Lector, crear_pool
from .herramientas import registrar
from .observabilidad import configurar_observabilidad
from .seguridad import AutenticacionPorClave
from .servicio import Servicio

log = logging.getLogger("expediente.gateway")

INSTRUCCIONES = """Servidor de solo lectura sobre la operación del back office de Banca de Consumo: expedientes y su avance en el
pipeline documental, reglas de validación, indicadores y rendimiento de los proveedores de IA. Para contar o promediar usa
estadisticas_expedientes o rendimiento_pipeline. Los datos personales (DNI, cuentas, contactos) nunca se devuelven."""


def crear_servidor(settings: Settings) -> FastMCP:
    """Servidor MCP con sus herramientas."""
    pool = crear_pool(settings)

    @lifespan
    async def ciclo_de_vida(_: FastMCP) -> AsyncIterator[dict[str, Any]]:
        async with pool:
            log.info("Gateway listo", extra={"entorno": settings.entorno, "version": __version__})
            yield {}

    mcp = FastMCP(name="expediente-gateway", instructions=INSTRUCCIONES, version=__version__, lifespan=ciclo_de_vida, mask_error_details=True)
    registrar(mcp, Servicio(settings), Consultas(Lector(pool)))

    @mcp.custom_route("/healthz", methods=["GET"])
    async def vivo(_: Request) -> JSONResponse:
        return JSONResponse({"estado": "ok"})

    return mcp


def crear_app(settings: Settings) -> Starlette:
    """Aplicación ASGI. Sin sesiones: cualquier réplica puede atender cada solicitud."""
    middleware = [Middleware(AutenticacionPorClave, claves=settings.api_keys())]
    return crear_servidor(settings).http_app(path="/mcp", stateless_http=True, middleware=middleware)


def app() -> Starlette:
    """Fábrica para uvicorn."""
    settings = get_settings()
    configurar_observabilidad(settings.log_level, settings.applicationinsights_connection_string, "expediente-gateway")
    return crear_app(settings)
