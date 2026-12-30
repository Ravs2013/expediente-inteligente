"""Datos personales según el rol.

Los campos sensibles salen siempre enmascarados: el valor completo se pide de a uno y queda auditado. Para el auditor,
además, el cliente y los titulares aparecen con iniciales.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..acceso.modelos import Usuario
from ..expedientes.dominio import TIPOS
from ..expedientes.valores import enmascarar, iniciales

OCULTO = "Texto oculto: contiene datos personales"
_REGLAS_CON_NOMBRES = frozenset({"titular", "cruce"})


def presentar_lista(expedientes: list[dict[str, Any]], usuario: Usuario) -> list[dict[str, Any]]:
    if usuario.ve_datos_personales:
        return expedientes
    return [{**e, "cliente": iniciales(e["cliente"])} for e in expedientes]


def presentar_detalle(expediente: dict[str, Any], usuario: Usuario) -> dict[str, Any]:
    """Copia del detalle con los datos personales que corresponden al rol."""
    detalle = {k: v for k, v in expediente.items() if k != "dni"}
    detalle["dni_enmascarado"] = enmascarar(expediente["dni"]) if expediente["dni"] else None
    detalle["documentos"] = [_documento(d, usuario) for d in expediente["documentos"]]
    if usuario.ve_datos_personales:
        return detalle
    detalle["cliente"] = iniciales(expediente["cliente"])
    detalle["reglas"] = [{**r, "detalle": OCULTO} if r["regla"] in _REGLAS_CON_NOMBRES else r for r in expediente["reglas"]]
    if expediente["decision"]:
        detalle["decision"] = {**expediente["decision"], "mensaje_texto": None}
    return detalle


def _documento(documento: dict[str, Any], usuario: Usuario) -> dict[str, Any]:
    tipo = TIPOS.get(documento["tipo"] or "")
    campos = {}
    for clave, campo in documento["campos"].items():
        definicion = tipo.campo(clave) if tipo else None
        sensible = definicion is not None and definicion.sensible
        campos[clave] = {**_campo(campo, clave, sensible, usuario), "sensible": sensible}
    return {**{k: v for k, v in documento.items() if k != "ruta"}, "campos": campos}


def _campo(campo: dict[str, Any], clave: str, sensible: bool, usuario: Usuario) -> dict[str, Any]:
    ocultar: Callable[[Any], str]
    if sensible:
        ocultar = enmascarar
    elif clave == "titular" and not usuario.ve_datos_personales:
        ocultar = iniciales
    else:
        return campo
    valores = {k: ocultar(campo[k]) if campo[k] is not None else None for k in ("valor", "valor_original")}
    return {**campo, **valores, "evidencia": OCULTO if campo["evidencia"] else None}
