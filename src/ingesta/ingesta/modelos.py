"""Documentos de la base de conocimiento y sus fragmentos."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

ROLES = ("supervisor", "analista", "auditor")
ROLES_OPERATIVOS = ("supervisor", "analista")


@dataclass(frozen=True)
class Seccion:
    """Texto en Markdown. ``pagina`` solo aplica a los PDF."""

    texto: str
    pagina: int | None = None


@dataclass(frozen=True)
class Documento:
    """Documento por indexar, con su visibilidad por rol."""

    id: str
    titulo: str
    tipo: str
    secciones: tuple[Seccion, ...]
    roles: tuple[str, ...] = ROLES
    uri: str | None = None
    fecha: str | None = None  # AAAA-MM-DD

    def huella(self, *extra: object) -> str:
        """Cambia si cambia el contenido, la visibilidad o la forma de vectorizarlo (``extra``)."""
        return hashlib.sha256(repr((self, extra)).encode()).hexdigest()


@dataclass(frozen=True)
class Fragmento:
    id: str
    contenido: str
    orden: int
    pagina: int | None = None
