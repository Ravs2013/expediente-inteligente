"""Autenticación del servicio que llama: clave en ``Authorization: Bearer``."""

from __future__ import annotations

import hmac

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

RUTAS_PUBLICAS = frozenset({"/healthz"})


class AutenticacionPorClave:
    """Middleware ASGI. Compara en tiempo constante para no filtrar información por la duración de la respuesta."""

    def __init__(self, app: ASGIApp, claves: frozenset[str]) -> None:
        self._app = app
        self._claves = [clave.encode() for clave in claves]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] not in RUTAS_PUBLICAS and not self._autorizada(Headers(scope=scope)):
            await JSONResponse({"error": "no_autorizado"}, status_code=401)(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _autorizada(self, cabeceras: Headers) -> bool:
        esquema, _, clave = cabeceras.get("authorization", "").partition(" ")
        return esquema.lower() == "bearer" and any(hmac.compare_digest(clave.strip().encode(), valida) for valida in self._claves)
