"""Segunda defensa de los datos personales y control del tamaño de las respuestas.

Las vistas ``mcp`` ya excluyen DNI, cuentas y contactos. Aquí se limpia además el texto libre y se recortan las listas.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

_PATRONES = (
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[correo omitido]"),
    (re.compile(r"(?<!\d)\d{3}-\d{3}-\d{12}-\d{2}(?!\d)"), "[cuenta omitida]"),
    (re.compile(r"(?<!\d)9\d{2}[\s-]?\d{3}[\s-]?\d{3}(?!\d)"), "[celular omitido]"),
    (re.compile(r"(?<!\d)\d{8,}(?!\d)"), "[número omitido]"),
)
_LISTAS_RECORTABLES = ("items", "eventos", "eventos_recientes", "reglas", "grupos")
_MINIMO_POR_LISTA = 3


def limpiar_texto(texto: str) -> str:
    """Reemplaza correos, cuentas, celulares y números largos (DNI, RUC) que aparezcan en texto libre."""
    for patron, reemplazo in _PATRONES:
        texto = patron.sub(reemplazo, texto)
    return texto


def preparar(valor: Any) -> Any:
    """Convierte los valores de PostgreSQL a JSON, limpia los textos y quita los nulos."""
    match valor:
        case dict():
            return {clave: preparar(v) for clave, v in valor.items() if v is not None}
        case list():
            return [preparar(v) for v in valor]
        case str():
            return limpiar_texto(valor)
        case datetime():
            return valor.isoformat(timespec="minutes")
        case date():
            return valor.isoformat()
        case Decimal() | float():
            return round(float(valor), 4)
        case _:
            return valor


def ajustar_tamano(respuesta: dict[str, Any], maximo: int) -> dict[str, Any]:
    """Quita los últimos elementos de las listas hasta que la respuesta quepa en ``maximo`` caracteres."""
    for clave in _LISTAS_RECORTABLES:
        lista = respuesta.get(clave) or []
        while len(json.dumps(respuesta, ensure_ascii=False)) > maximo and len(lista) > _MINIMO_POR_LISTA:
            lista.pop()
            respuesta["truncado"] = True
    return respuesta
