"""Evidencia del agente de datos: cada llamada a herramienta emparejada con su resultado.

El gateway MCP devuelve los errores con forma fija: ``{"error": {"tipo", "mensaje", "reintentable", "sugerencia"}}``.
``leer_error_herramienta`` los reconoce aunque el adaptador los envuelva en otro texto.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage

from ...observabilidad import METRICAS

TIPOS_SIN_ACCESO = frozenset({"permiso", "politica"})
SIN_GATEWAY: dict[str, Any] = {
    "tool": "gateway",
    "args": {},
    "content": "",
    "status": "error",
    "error": {"tipo": "no_disponible", "mensaje": "El gateway MCP no responde", "reintentable": True, "sugerencia": None},
}
_MARCA_ERROR = '{"error"'


def texto_de(msg: AnyMessage | Any) -> str:
    """Texto plano de un mensaje, sea cadena o lista de bloques de contenido."""
    contenido = getattr(msg, "content", msg)
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido)
    return str(contenido or "")


def leer_error_herramienta(contenido: str) -> dict[str, Any] | None:
    """Devuelve el error tipado de un resultado de herramienta, o ``None`` si el resultado no es un error."""
    inicio = contenido.find(_MARCA_ERROR)
    if inicio >= 0:
        try:
            datos, _ = json.JSONDecoder().raw_decode(contenido[inicio:])
        except json.JSONDecodeError:
            datos = None
        error = datos.get("error") if isinstance(datos, dict) else None
        if isinstance(error, dict) and error.get("tipo"):
            return {
                "tipo": str(error["tipo"]),
                "mensaje": str(error.get("mensaje") or ""),
                "reintentable": bool(error.get("reintentable")),
                "sugerencia": error.get("sugerencia"),
            }
    return None


def sin_acceso(evidencia: list[dict[str, Any]]) -> bool:
    """True si alguna herramienta rechazó la consulta por permisos o por política de datos."""
    return any((e.get("error") or {}).get("tipo") in TIPOS_SIN_ACCESO for e in evidencia)


def datos_no_disponibles(evidencia: list[dict[str, Any]]) -> bool:
    """True si alguna consulta falló por una causa pasajera: los datos pueden existir, pero no se pudieron leer."""
    return any((e.get("error") or {}).get("reintentable") for e in evidencia)


def extraer_evidencia(messages: list[AnyMessage], max_chars: int = 7000) -> list[dict[str, Any]]:
    """Empareja cada llamada a herramienta con su resultado y registra la métrica de llamadas."""
    llamadas: dict[str | None, dict[str, Any]] = {}
    evidencia: list[dict[str, Any]] = []
    for m in messages:
        if isinstance(m, AIMessage):
            for tc in m.tool_calls:
                llamadas[tc["id"]] = {**tc}
        elif isinstance(m, ToolMessage):
            llamada = llamadas.get(m.tool_call_id, {})
            contenido = texto_de(m)
            fallo = getattr(m, "status", "success") == "error"
            error = None
            if fallo or contenido.lstrip().startswith(_MARCA_ERROR):
                error = leer_error_herramienta(contenido)
            if error is None and fallo:
                # Sin la forma del gateway, el fallo es del transporte: no llegó a responder.
                error = {"tipo": "no_disponible", "mensaje": contenido[:300], "reintentable": True, "sugerencia": None}
            nombre = llamada.get("name") or m.name or "desconocida"
            METRICAS.herramientas.add(1, {"herramienta": nombre, "estado": "error" if error else "ok", "tipo_error": (error or {}).get("tipo", "ninguno")})
            item: dict[str, Any] = {"tool": nombre, "args": llamada.get("args", {}), "content": contenido[:max_chars], "status": "error" if error else "ok"}
            if error:
                item["error"] = error
            evidencia.append(item)
    return evidencia
