"""Errores de las herramientas con forma fija.

El agente los recibe como JSON dentro del resultado MCP (``isError: true``)::

    {"error": {"tipo": "permiso", "mensaje": "...", "reintentable": false, "sugerencia": "..."}}

``tipo`` le permite decidir sin interpretar texto libre: no insistir ante un ``permiso``, seguir la ``sugerencia`` ante un
``no_encontrado`` o reintentar un ``transitorio``.
"""

from __future__ import annotations

import json
from typing import Literal

from fastmcp.exceptions import ToolError

TipoError = Literal["permiso", "no_encontrado", "transitorio"]


class ErrorHerramienta(ToolError):
    """Error que se entrega al agente."""

    def __init__(self, tipo: TipoError, mensaje: str, *, sugerencia: str | None = None) -> None:
        self.tipo = tipo
        cuerpo = {"tipo": tipo, "mensaje": mensaje, "reintentable": tipo == "transitorio", "sugerencia": sugerencia}
        super().__init__(json.dumps({"error": cuerpo}, ensure_ascii=False))
