"""Salida estructurada validada con Pydantic, con reparación y respaldo entre proveedores.

Los nodos que clasifican, califican o juzgan piden al modelo un objeto con un esquema fijo
(``asistente/graph/schemas.py``). ``SalidaEstructurada``:

1. envía al proveedor una versión reducida del esquema (``esquema_para_proveedor``), sin las palabras
   clave que algunos proveedores rechazan o ignoran (longitudes, patrones, rangos, títulos);
2. valida la respuesta localmente con el modelo Pydantic completo, incluidas las reglas que dependen
   del turno: el ``contexto`` de la llamada llega a los validadores como ``info.context``;
3. si la respuesta no cumple, devuelve al modelo los errores de validación para que la corrija, hasta
   ``max_reparaciones`` veces;
4. si el proveedor falla o no logra una salida válida, repite con el siguiente modelo de la cadena.

Cada proveedor recibe el método que mejor soporta: Gemini, ``response_format`` con ``json_schema``
estricto; Groq, una llamada forzada a una función cuyos parámetros son el esquema.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from ..observabilidad import METRICAS

log = logging.getLogger("expediente.modelos.salida_estructurada")

PALABRAS_NO_ENVIADAS = frozenset(
    {
        "title",
        "default",
        "examples",
        "pattern",
        "format",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "uniqueItems",
    }
)
_BLOQUE_CODIGO = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


class ErrorSalidaEstructurada(RuntimeError):
    """Ningún modelo de la cadena produjo una salida válida. ``sin_respuesta``: ni siquiera respondieron."""

    def __init__(self, esquema: str, fallos: list[str], *, sin_respuesta: bool = False) -> None:
        super().__init__(f"No se obtuvo un {esquema} válido: {' | '.join(fallos) or 'sin modelos'}")
        self.esquema = esquema
        self.fallos = fallos
        self.sin_respuesta = sin_respuesta


def esquema_para_proveedor(modelo: type[BaseModel], *, estricto: bool) -> dict[str, Any]:
    """JSON Schema del modelo listo para enviarse al proveedor.

    Resuelve ``$ref``/``$defs`` en línea y quita ``PALABRAS_NO_ENVIADAS``. Con ``estricto`` marca todas
    las propiedades como obligatorias y prohíbe propiedades adicionales, como exige el modo estricto de
    ``json_schema``. Las reglas quitadas no se pierden: se aplican al validar localmente.
    """
    esquema = modelo.model_json_schema()
    definiciones = esquema.pop("$defs", {})

    def limpiar(nodo: Any) -> Any:
        if isinstance(nodo, list):
            return [limpiar(x) for x in nodo]
        if not isinstance(nodo, dict):
            return nodo
        if "$ref" in nodo:
            referido = definiciones[nodo["$ref"].rsplit("/", 1)[-1]]
            return limpiar({**referido, **{k: v for k, v in nodo.items() if k != "$ref"}})
        salida = {k: limpiar(v) for k, v in nodo.items() if k not in PALABRAS_NO_ENVIADAS and k != "properties"}
        if "properties" in nodo:
            salida["properties"] = {nombre: limpiar(sub) for nombre, sub in nodo["properties"].items()}
            if estricto:
                salida["required"] = list(nodo["properties"])
                salida["additionalProperties"] = False
        return salida

    limpio: dict[str, Any] = limpiar(esquema)
    return limpio


def mensaje_reparacion(error: ValidationError) -> str:
    """Explica los errores de validación de forma que el modelo pueda corregirlos."""
    lineas = []
    for e in error.errors():
        ubicacion = ".".join(str(p) for p in e["loc"]) or "respuesta"
        lineas.append(f"- {ubicacion}: {e['msg'].removeprefix('Value error, ')}")
    return "Tu respuesta anterior no cumple el formato pedido:\n" + "\n".join(lineas) + "\nResponde de nuevo con el objeto corregido."


def _texto(contenido: Any) -> str:
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido)
    return str(contenido or "")


def extraer_datos(respuesta: BaseMessage) -> tuple[str, Any, str | None]:
    """Obtiene el objeto devuelto por el modelo.

    Devuelve ``(texto, datos, error)``: ``texto`` es la salida tal como llegó (para pedir la reparación),
    ``datos`` el objeto ya decodificado y ``error`` una explicación si no se pudo decodificar.
    """
    llamadas = getattr(respuesta, "tool_calls", None) or []
    if llamadas:
        argumentos = llamadas[0].get("args") or {}
        return json.dumps(argumentos, ensure_ascii=False), argumentos, None
    invalidas = getattr(respuesta, "invalid_tool_calls", None) or []
    if invalidas:
        crudo = str(invalidas[0].get("args") or "")
        return crudo, None, "Los argumentos de la función no son JSON válido. Vuelve a llamarla con un objeto JSON correcto."
    texto = _texto(getattr(respuesta, "content", "")).strip()
    bloque = _BLOQUE_CODIGO.match(texto)
    if bloque:
        texto = bloque.group(1)
    if not texto:
        return "", None, "La respuesta llegó vacía. Responde solo con el objeto JSON pedido."
    try:
        return texto, json.loads(texto), None
    except json.JSONDecodeError as exc:
        return texto, None, f"La respuesta no es JSON válido ({exc.msg}). Responde solo con el objeto JSON pedido."


class SalidaEstructurada[T: BaseModel]:
    """Obtiene de una cadena de modelos un objeto ``esquema`` válido."""

    def __init__(self, modelos: Sequence[BaseChatModel], esquema: type[T], *, max_reparaciones: int = 1) -> None:
        if not modelos:
            raise ValueError("SalidaEstructurada necesita al menos un modelo")
        self.esquema = esquema
        self.nombre = esquema.__name__
        self.max_reparaciones = max_reparaciones
        self._descripcion = (esquema.__doc__ or self.nombre).strip().splitlines()[0]
        self._cadena = [(getattr(m, "proveedor", "") or "desconocido", self._enlazar(m)) for m in modelos]

    def _enlazar(self, modelo: BaseChatModel) -> Any:
        if getattr(modelo, "proveedor", "") == "gemini":
            formato = {
                "type": "json_schema",
                "json_schema": {"name": self.nombre, "schema": esquema_para_proveedor(self.esquema, estricto=True), "strict": True},
            }
            return modelo.bind(response_format=formato)
        funcion = {
            "type": "function",
            "function": {"name": self.nombre, "description": self._descripcion, "parameters": esquema_para_proveedor(self.esquema, estricto=False)},
        }
        return modelo.bind_tools([funcion], tool_choice=self.nombre, parallel_tool_calls=False)

    async def ainvoke(self, entrada: str | Sequence[BaseMessage], *, contexto: Mapping[str, Any] | None = None) -> T:
        """Llama a la cadena de modelos y devuelve el objeto validado.

        ``contexto`` llega a los validadores del esquema (``info.context``) para reglas que dependen del
        turno, como "los ids devueltos deben estar entre los fragmentos entregados".
        """
        mensajes: list[BaseMessage] = [HumanMessage(entrada)] if isinstance(entrada, str) else list(entrada)
        contexto_validacion = dict(contexto or {})
        fallos: list[str] = []
        sin_respuesta = True
        for posicion, (proveedor, enlazado) in enumerate(self._cadena):
            if posicion > 0:
                METRICAS.salida_estructurada.add(1, {"esquema": self.nombre, "proveedor": proveedor, "evento": "respaldo"})
            historial = list(mensajes)
            for intento in range(self.max_reparaciones + 1):
                try:
                    respuesta = await enlazado.ainvoke(historial)
                except Exception as exc:  # cualquier error del proveedor activa el respaldo
                    fallos.append(f"{proveedor}: {type(exc).__name__}: {str(exc)[:200]}")
                    log.warning(
                        "El proveedor falló en una salida estructurada", extra={"esquema": self.nombre, "proveedor": proveedor, "error": type(exc).__name__}
                    )
                    break
                sin_respuesta = False
                texto, datos, error = extraer_datos(respuesta)
                if error is None:
                    try:
                        return self.esquema.model_validate(datos, context=contexto_validacion)
                    except ValidationError as exc:
                        error = mensaje_reparacion(exc)
                if intento < self.max_reparaciones:
                    METRICAS.salida_estructurada.add(1, {"esquema": self.nombre, "proveedor": proveedor, "evento": "reparacion"})
                    historial = [*mensajes, AIMessage(content=texto or "(respuesta vacía)"), HumanMessage(error)]
                else:
                    fallos.append(f"{proveedor}: {error[:300]}")
        METRICAS.salida_estructurada.add(1, {"esquema": self.nombre, "proveedor": "todos", "evento": "fallo"})
        raise ErrorSalidaEstructurada(self.nombre, fallos, sin_respuesta=sin_respuesta)
