"""Detección y enmascarado de datos personales con formatos peruanos.

Es la segunda línea de defensa: la primera son las vistas del gateway MCP, que no contienen DNI, cuentas ni contactos. Aquí
se protegen la respuesta final, los registros de turnos y los datos de evaluación.
"""

from __future__ import annotations

import re

_INSTITUCIONAL = re.compile(r"@([a-z0-9-]+\.)*(gob\.pe)$", re.IGNORECASE)

# El orden importa: primero los números más largos para no cortar un RUC como si fuera DNI.
_PATRONES: list[tuple[str, re.Pattern[str]]] = [
    ("cci", re.compile(r"(?<!\d)\d{3}-?\d{3}-?\d{12}-?\d{2}(?!\d)")),
    ("tarjeta", re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{4}(?!\d)")),
    ("ruc_persona", re.compile(r"(?<!\d)(10|15|17)\d{9}(?!\d)")),
    ("celular", re.compile(r"(?<!\d)9\d{2}[\s-]?\d{3}[\s-]?\d{3}(?!\d)")),
    ("dni", re.compile(r"(?<!\d)\d{8}(?!\d)")),
    ("correo", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
]

_ETIQUETAS = {
    "cci": "[cuenta omitida]",
    "tarjeta": "[tarjeta omitida]",
    "ruc_persona": "[RUC omitido]",
    "celular": "[celular omitido]",
    "dni": "[DNI omitido]",
    "correo": "[correo personal omitido]",
}


def redact(texto: str) -> tuple[str, dict[str, int]]:
    """Devuelve el texto enmascarado y cuántos datos de cada tipo se encontraron."""
    conteo: dict[str, int] = {}
    for nombre, patron in _PATRONES:

        def _reemplazo(m: re.Match[str], nombre: str = nombre) -> str:
            if nombre == "correo" and _INSTITUCIONAL.search(m.group(0)):
                return m.group(0)  # correos institucionales @*.gob.pe (entidades públicas) se conservan
            conteo[nombre] = conteo.get(nombre, 0) + 1
            return _ETIQUETAS[nombre]

        texto = patron.sub(_reemplazo, texto)
    return texto, conteo
