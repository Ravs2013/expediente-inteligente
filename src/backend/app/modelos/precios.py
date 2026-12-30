"""Costo estimado de un turno a partir del uso de tokens que reporta cada modelo.

Los modelos configurados por defecto se usan en el nivel gratuito de sus proveedores, sin cobro por token. Con un plan de
pago, ``PRECIOS_MODELOS_JSON`` define los precios en USD por millón de tokens::

    {"gemini-3.5-flash-lite": {"entrada": 0.10, "salida": 0.40}}
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

log = logging.getLogger("expediente.modelos.precios")


@dataclass(frozen=True)
class Consumo:
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0


@lru_cache
def _precios() -> dict[str, dict[str, float]]:
    try:
        precios: dict[str, dict[str, float]] = json.loads(os.getenv("PRECIOS_MODELOS_JSON") or "{}")
    except json.JSONDecodeError:
        log.error("PRECIOS_MODELOS_JSON no es un JSON válido: el costo se registra en cero")
        return {}
    return precios


def estimar(uso_por_modelo: Mapping[str, Mapping[str, Any]]) -> Consumo:
    """Suma los tokens y el costo de todos los modelos usados en un turno."""
    entrada = salida = 0
    costo = 0.0
    for modelo, uso in uso_por_modelo.items():
        tokens_entrada, tokens_salida = int(uso.get("input_tokens", 0)), int(uso.get("output_tokens", 0))
        precio = _precios().get(modelo, {})
        entrada += tokens_entrada
        salida += tokens_salida
        costo += (tokens_entrada * precio.get("entrada", 0.0) + tokens_salida * precio.get("salida", 0.0)) / 1_000_000
    return Consumo(entrada, salida, round(costo, 6))
