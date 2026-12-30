"""Roles y usuario autenticado."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Rol(StrEnum):
    """Rol de una cuenta.

    - ``supervisor``: opera expedientes, ve la carga del equipo, reabre casos y administra cuentas.
    - ``analista``: trabaja la bandeja, corrige campos y decide expedientes.
    - ``auditor``: solo lectura, con los datos personales siempre enmascarados.
    """

    SUPERVISOR = "supervisor"
    ANALISTA = "analista"
    AUDITOR = "auditor"

    @property
    def nombre(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True)
class Usuario:
    """Usuario autenticado de una solicitud."""

    id: str
    nombre: str
    rol: Rol
    equipo: str | None = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def puede_operar(self) -> bool:
        """Carga documentos, corrige campos y decide expedientes."""
        return self.rol in (Rol.ANALISTA, Rol.SUPERVISOR)

    @property
    def ve_datos_personales(self) -> bool:
        """Puede revelar un dato enmascarado o abrir un documento original; cada acceso queda auditado."""
        return self.puede_operar

    @property
    def actor(self) -> str:
        """Identificador del usuario en la línea de tiempo del expediente."""
        return f"usuario:{self.id}"

    def seudonimo(self, sal: str) -> str:
        """Seudónimo estable (SHA-256 con sal) para registros y métricas."""
        return hashlib.sha256(f"{sal}:{self.id}".encode()).hexdigest()[:16]

    def cabeceras_gateway(self) -> dict[str, str]:
        """Identidad que la API declara al gateway MCP en cada llamada (patrón de subsistema confiable)."""
        return {"X-User-Id": self.id, "X-User-Role": self.rol.value, "X-Request-Id": self.request_id}

    def como_dict(self) -> dict[str, Any]:
        return {
            "usuario": self.id,
            "nombre": self.nombre,
            "rol": self.rol.value,
            "rol_nombre": self.rol.nombre,
            "equipo": self.equipo,
            "puede_operar": self.puede_operar,
            "ve_datos_personales": self.ve_datos_personales,
        }
