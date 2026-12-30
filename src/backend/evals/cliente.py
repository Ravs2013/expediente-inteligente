"""Cliente HTTP del asistente para las evaluaciones.

Con una cuenta de supervisor prepara una cuenta por rol y las desactiva al terminar: las preguntas se hacen con los permisos
reales de cada rol y quedan identificadas en la auditoría.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from app.acceso.modelos import Rol

INTENTOS_POR_LIMITE = 5
ESPERA_POR_LIMITE_S = 15.0


@dataclass(frozen=True)
class Respuesta:
    """Respuesta del asistente. La traza (herramientas, contextos, intención) solo llega a los supervisores."""

    texto: str
    latencia_ms: int
    citas: int = 0
    intencion: str | None = None
    herramientas: frozenset[str] = frozenset()
    contextos: list[str] = field(default_factory=list)

    @classmethod
    def desde_api(cls, datos: dict[str, Any], latencia_ms: int) -> Respuesta:
        traza = datos.get("debug") or {}
        return cls(
            texto=datos.get("answer") or "",
            latencia_ms=latencia_ms,
            citas=len(datos.get("citations") or []),
            intencion=traza.get("intent"),
            herramientas=frozenset(llamada["tool"] for llamada in traza.get("tool_calls") or []),
            contextos=traza.get("contexts") or [],
        )


class ClienteAsistente:
    def __init__(self, http: httpx.AsyncClient, tokens: dict[Rol, str]) -> None:
        self._http = http
        self._tokens = tokens

    async def preguntar(self, pregunta: str, rol: Rol) -> Respuesta:
        """Hace una pregunta en una conversación nueva. Respeta el límite de preguntas por minuto de la API."""
        cabeceras = {"Authorization": f"Bearer {self._tokens[rol]}"}
        for intento in range(INTENTOS_POR_LIMITE):
            if intento:
                await asyncio.sleep(ESPERA_POR_LIMITE_S)
            inicio = time.perf_counter()
            respuesta = await self._http.post("/v1/chat/invoke", json={"message": pregunta, "debug": True}, headers=cabeceras)
            if respuesta.status_code != httpx.codes.TOO_MANY_REQUESTS:
                break
        respuesta.raise_for_status()
        return Respuesta.desde_api(respuesta.json(), int((time.perf_counter() - inicio) * 1000))


@asynccontextmanager
async def abrir_cliente(http: httpx.AsyncClient, usuario: str, clave: str, roles: Iterable[Rol]) -> AsyncIterator[ClienteAsistente]:
    """Inicia sesión como supervisor y prepara una cuenta de evaluación por cada rol."""
    supervisor = {"Authorization": f"Bearer {await _iniciar_sesion(http, usuario, clave)}"}
    cuentas = {rol: {"nombre": f"Evaluación ({rol.value})", "rol": rol.value, "equipo": "Evaluaciones"} for rol in set(roles)}
    try:
        yield ClienteAsistente(http, {rol: await _preparar_cuenta(http, supervisor, rol, datos) for rol, datos in cuentas.items()})
    finally:
        for rol, datos in cuentas.items():
            await http.put(f"/v1/cuentas/{_nombre(rol)}", json={**datos, "activo": False}, headers=supervisor)


def _nombre(rol: Rol) -> str:
    return f"evaluacion.{rol.value}"


async def _iniciar_sesion(http: httpx.AsyncClient, usuario: str, clave: str) -> str:
    respuesta = await http.post("/v1/sesion", json={"usuario": usuario, "clave": clave})
    respuesta.raise_for_status()
    token: str = respuesta.json()["token"]
    return token


async def _preparar_cuenta(http: httpx.AsyncClient, supervisor: dict[str, str], rol: Rol, datos: dict[str, str]) -> str:
    """Crea o reactiva la cuenta del rol, cambia su contraseña temporal y devuelve su token."""
    usuario = _nombre(rol)
    respuesta = await http.post("/v1/cuentas", json={**datos, "usuario": usuario}, headers=supervisor)
    if respuesta.status_code == httpx.codes.CONFLICT:
        (await http.put(f"/v1/cuentas/{usuario}", json={**datos, "activo": True}, headers=supervisor)).raise_for_status()
        respuesta = await http.post(f"/v1/cuentas/{usuario}/clave", headers=supervisor)
    respuesta.raise_for_status()
    temporal = respuesta.json()["clave_temporal"]
    sesion = {"Authorization": f"Bearer {await _iniciar_sesion(http, usuario, temporal)}"}
    cambio = await http.post("/v1/sesion/clave", json={"actual": temporal, "nueva": secrets.token_urlsafe(24)}, headers=sesion)
    cambio.raise_for_status()
    token: str = cambio.json()["token"]
    return token
