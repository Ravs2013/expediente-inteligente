"""Usuario final de cada llamada.

El gateway solo es accesible desde la red interna y con su clave, así que confía en la identidad que declara la API, que ya
validó la sesión (patrón de subsistema confiable). Sin un rol válido se asume el de menor privilegio.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum

from fastmcp.server.dependencies import get_http_headers


class Rol(StrEnum):
    SUPERVISOR = "supervisor"
    ANALISTA = "analista"
    AUDITOR = "auditor"


@dataclass(frozen=True)
class Identidad:
    id: str
    rol: Rol
    request_id: str

    def seudonimo(self, sal: str) -> str:
        """El mismo seudónimo que registra la API (SHA-256 con sal)."""
        return hashlib.sha256(f"{sal}:{self.id}".encode()).hexdigest()[:16]


def identidad_actual() -> Identidad:
    """Identidad de la llamada MCP en curso, según las cabeceras que envía la API."""
    cabeceras = get_http_headers(include_all=True)
    rol = cabeceras.get("x-user-role", "")
    return Identidad(
        id=cabeceras.get("x-user-id", "desconocido"),
        rol=Rol(rol) if rol in Rol else Rol.AUDITOR,
        request_id=cabeceras.get("x-request-id", "-"),
    )
