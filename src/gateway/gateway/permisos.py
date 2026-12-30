"""Autorización por herramienta.

Es la capa que protege los datos aunque una inyección convenza al modelo: el gateway solo ejecuta lo que el rol del usuario
permite, y solo lee vistas minimizadas.
"""

from __future__ import annotations

from .identidad import Rol

TODOS = frozenset(Rol)
SOLO_SUPERVISOR = frozenset({Rol.SUPERVISOR})

PERMISOS: dict[str, frozenset[Rol]] = {
    "buscar_expedientes": TODOS,
    "obtener_expediente": TODOS,
    "historial_expediente": TODOS,
    "reglas_fallidas": TODOS,
    "estadisticas_expedientes": TODOS,
    "sla_en_riesgo": TODOS,
    "rendimiento_pipeline": TODOS,
    "carga_analistas": SOLO_SUPERVISOR,
}


def permitido(herramienta: str, rol: Rol) -> bool:
    """Una herramienta sin permisos declarados no la puede usar nadie."""
    return rol in PERMISOS.get(herramienta, frozenset())
