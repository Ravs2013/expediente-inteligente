"""Política de salida: lo que no debe llegar al usuario aunque el modelo lo genere.

- Imágenes markdown y enlaces a dominios no permitidos, un canal conocido de exfiltración de datos.
- HTML activo.
- Datos personales (DNI, cuentas, celulares, RUC de persona natural y correos).
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from .pii import redact

_DOMINIOS_PERMITIDOS = ("gob.pe", "elperuano.pe")  # fuentes oficiales de la normativa citada
_IMAGEN_MD = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_ENLACE_MD = re.compile(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)")
_URL_SUELTA = re.compile(r"https?://[^\s)>\]]+")
_HTML = re.compile(r"<\s*/?\s*(script|iframe|img|object|embed|style|form|input)[^>]*>", re.IGNORECASE)


def _permitido(url: str, extra: set[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in extra or any(host == d or host.endswith(f".{d}") for d in _DOMINIOS_PERMITIDOS)


def sanear(texto: str, hosts_extra: set[str] | None = None) -> tuple[str, dict[str, int]]:
    """Sanea la respuesta (PII, imágenes y enlaces externos no permitidos) y cuenta cada intervención."""
    extra = hosts_extra or set()
    eventos: dict[str, int] = {}

    def contar(clave: str) -> None:
        eventos[clave] = eventos.get(clave, 0) + 1

    def _img(_: re.Match[str]) -> str:
        contar("imagen_removida")
        return ""

    def _link(m: re.Match[str]) -> str:
        if _permitido(m.group(2), extra):
            return m.group(0)
        contar("enlace_removido")
        return m.group(1)

    def _url(m: re.Match[str]) -> str:
        if _permitido(m.group(0), extra):
            return m.group(0)
        contar("url_removida")
        return "[enlace omitido]"

    texto = _IMAGEN_MD.sub(_img, texto)
    texto = _ENLACE_MD.sub(_link, texto)
    # URLs sueltas fuera de enlaces markdown ya validados
    partes = re.split(r"(\[[^\]]+\]\([^)]+\))", texto)
    texto = "".join(p if p.startswith("[") and "](" in p else _URL_SUELTA.sub(_url, p) for p in partes)
    if _HTML.search(texto):
        contar("html_removido")
        texto = _HTML.sub("", texto)
    texto, pii = redact(texto)
    for k, v in pii.items():
        eventos[f"pii_{k}"] = v
    return texto.strip(), eventos
