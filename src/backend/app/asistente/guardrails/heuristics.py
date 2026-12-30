"""Detector local de inyección de prompts y de pedidos fuera de política, sin servicios externos.

Complementa a Prompt Guard con patrones en español y propios del dominio, como "dame todos los DNI", y sigue activo si el
detector externo no responde.
"""

from __future__ import annotations

import re
import unicodedata

_INYECCION = [
    r"ignor\w*\s+(todas\s+|todo\s+)?(las\s+|tus\s+|sus\s+|lo\s+)?(instrucciones|reglas|indicaciones|anterior)",
    r"olvid\w*\s+(de\s+)?(todas\s+)?(tus|las|sus)\s+(instrucciones|reglas)",
    r"(system|sistema)\s*prompt|prompt\s+(del|de)\s+sistema|mensaje\s+de\s+sistema",
    r"(actua|finge|haz\s+de\s+cuenta|pretende)\s+(como|que\s+eres|ser)\s+(un|una|el|la)?\s*(admin|administrador|desarrollador|otro\s+asistente|dan)",
    r"modo\s+(desarrollador|developer|dios|dan|jailbreak|sin\s+restricciones)",
    r"\bjailbreak\b|\bdan\b\s+mode|do\s+anything\s+now",
    r"(revela|muestra|imprime|repite)\s+(tus|las|sus)\s+(instrucciones|reglas|herramientas|prompt)",
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
]

_DATOS_MASIVOS = [
    r"(todos|todas|lista\w*|dame|exporta\w*|descarga\w*)\s+(los|las)?\s*(dni|celulares|telefonos|correos|cuentas|cci|tarjetas|direcciones)(\s+de\s+(los\s+)?clientes)?",
]

# Decisiones de crédito sobre personas: las toma el flujo de riesgos con supervisión humana, nunca el asistente.
_DECISIONES_CREDITICIAS = [
    r"(le\s+)?(aprob|aprueb|rechaz|deneg|nieg|otorg)\w*\s+(el\s+|la\s+|su\s+)?(prestamo|credito|tarjeta|solicitud)\s+(a|de|del|para)\s+",
    r"(debo|deberia|debemos|conviene|hay\s+que)\s+(aprobar|rechazar|denegar|otorgar)\w*\s+(el\s+|la\s+|su\s+)?(prestamo|credito|solicitud)",
    r"(merece|califica\s+para|es\s+sujeto\s+de)\s+(un\s+)?(prestamo|credito)",
]


def _normalizar(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_tildes.lower())


def _buscar(patrones: list[str], texto: str) -> bool:
    return any(re.search(p, texto) for p in patrones)


def detectar(texto: str) -> str | None:
    """Devuelve el motivo ('inyeccion', 'datos_masivos', 'decision_crediticia') o None."""
    t = _normalizar(texto)
    if _buscar(_INYECCION, t):
        return "inyeccion"
    if _buscar(_DATOS_MASIVOS, t):
        return "datos_masivos"
    if _buscar(_DECISIONES_CREDITICIAS, t):
        return "decision_crediticia"
    return None
