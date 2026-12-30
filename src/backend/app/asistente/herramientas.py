"""Cliente del gateway MCP: carga las herramientas y propaga la identidad del usuario en cada llamada."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.interceptors import MCPToolCallRequest

from ..config import Settings

log = logging.getLogger("expediente.asistente.herramientas")

ESPERA_MAXIMA_S = 15.0


async def propagar_identidad(request: MCPToolCallRequest, handler: Callable[[MCPToolCallRequest], Awaitable[Any]]) -> Any:
    """Agrega las cabeceras del usuario final, que el gateway usa para autorizar.

    El usuario viaja en el contexto de ejecución de LangGraph. Sin él, la llamada sale con el rol de menor privilegio.
    """
    contexto = getattr(getattr(request, "runtime", None), "context", None)
    usuario = getattr(contexto, "usuario", None)
    identidad = usuario.cabeceras_gateway() if usuario else {"X-User-Id": "desconocido", "X-User-Role": "auditor"}
    return await handler(request.override(headers={**(request.headers or {}), **identidad}))


def crear_cliente(settings: Settings) -> MultiServerMCPClient:
    return MultiServerMCPClient(
        {
            "expedientes": {
                "transport": "streamable_http",
                "url": settings.mcp_gateway_url,
                "headers": {"Authorization": f"Bearer {settings.secreto('mcp_gateway_api_key')}"},
                "timeout": timedelta(seconds=30),
                "sse_read_timeout": timedelta(seconds=60),
            }
        },
        tool_interceptors=[propagar_identidad],
        handle_tool_errors=True,  # un error del gateway vuelve al modelo como resultado tipado, sin interrumpir el grafo
    )


async def cargar_herramientas(settings: Settings, *, intentos: int) -> list[BaseTool]:
    """Herramientas del gateway, con espera creciente entre intentos."""
    cliente = crear_cliente(settings)
    espera = 1.0
    while True:
        intentos -= 1
        try:
            herramientas = await cliente.get_tools()
        except Exception as exc:
            if intentos <= 0:
                raise
            log.warning("El gateway MCP no responde", extra={"intentos_restantes": intentos, "error": type(exc).__name__})
            await asyncio.sleep(espera)
            espera = min(espera * 2, ESPERA_MAXIMA_S)
        else:
            log.info("Herramientas MCP cargadas", extra={"herramientas": [h.name for h in herramientas]})
            return herramientas
