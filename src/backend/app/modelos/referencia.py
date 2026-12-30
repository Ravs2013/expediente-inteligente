"""Referencias a modelos con el formato ``proveedor:modelo``."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import cast, get_args

from ..config import Proveedor, Settings

log = logging.getLogger("expediente.modelos")

PROVEEDORES: tuple[Proveedor, ...] = get_args(Proveedor)
DESACTIVADO = frozenset({"", "ninguno"})


@dataclass(frozen=True)
class ModeloRef:
    proveedor: Proveedor
    modelo: str

    def __str__(self) -> str:
        return f"{self.proveedor}:{self.modelo}"


def leer_modelo(texto: str | None) -> ModeloRef | None:
    """``"groq:openai/gpt-oss-20b"`` como ``ModeloRef``; vacío o ``"ninguno"`` desactiva la función."""
    texto = (texto or "").strip()
    if texto.lower() in DESACTIVADO:
        return None
    proveedor, separador, modelo = (parte.strip() for parte in texto.partition(":"))
    if not separador or not modelo:
        raise ValueError(f"El modelo «{texto}» no indica su proveedor: usa proveedor:modelo")
    if proveedor.lower() not in PROVEEDORES:
        raise ValueError(f"Proveedor no soportado en «{texto}»: usa uno de {', '.join(PROVEEDORES)}")
    return ModeloRef(cast(Proveedor, proveedor.lower()), modelo)


def modelos_con_clave(settings: Settings, *textos: str | None) -> list[ModeloRef]:
    """Modelos, en orden de preferencia, cuyo proveedor tiene clave configurada."""
    disponibles: list[ModeloRef] = []
    for texto in textos:
        ref = leer_modelo(texto)
        if ref is None or ref in disponibles:
            continue
        if settings.clave(ref.proveedor):
            disponibles.append(ref)
        else:
            log.warning("Se omite el modelo %s: su proveedor no tiene clave", ref)
    return disponibles
