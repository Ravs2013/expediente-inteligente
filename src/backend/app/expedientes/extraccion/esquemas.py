"""JSON Schema de las respuestas de clasificación y extracción.

Todos los objetos prohíben propiedades adicionales y exigen todas las declaradas, como pide el modo estricto de Groq.
"""

from __future__ import annotations

from typing import Any

from ..dominio import TIPO_OTRO, TIPOS, TipoCampo, TipoDocumento

type Esquema = dict[str, Any]


def _objeto(propiedades: dict[str, Esquema]) -> Esquema:
    return {"type": "object", "properties": propiedades, "required": list(propiedades), "additionalProperties": False}


def _lista(elemento: Esquema) -> Esquema:
    return {"type": "array", "items": elemento}


_TEXTO: Esquema = {"type": "string"}
_NUMERO: Esquema = {"type": "number"}

_VALOR_POR_TIPO: dict[TipoCampo, Esquema] = {
    "texto": {"type": ["string", "null"]},
    "fecha": {"type": ["string", "null"]},
    "monto": {"type": ["number", "null"]},
    "porcentaje": {"type": ["number", "null"]},
    "booleano": {"type": ["boolean", "null"]},
    "lista": {**_lista(_TEXTO), "type": ["array", "null"]},
    "movimientos": {**_lista(_objeto({"fecha": _TEXTO, "comercio": _TEXTO, "importe": _NUMERO})), "type": ["array", "null"]},
}

CLASIFICACION: Esquema = _objeto({"tipo": {"type": "string", "enum": [*TIPOS, TIPO_OTRO]}, "confianza": _NUMERO, "motivo": _TEXTO})


def de_extraccion(tipo: TipoDocumento) -> Esquema:
    """Un objeto ``{valor, evidencia, pagina, confianza}`` por cada campo del tipo de documento."""
    campos = {
        campo.clave: _objeto(
            {
                "valor": _VALOR_POR_TIPO[campo.tipo],
                "evidencia": {"type": ["string", "null"]},
                "pagina": {"type": ["integer", "null"]},
                "confianza": _NUMERO,
            }
        )
        for campo in tipo.campos
    }
    return _objeto({"campos": _objeto(campos), "observaciones": _lista(_TEXTO)})
