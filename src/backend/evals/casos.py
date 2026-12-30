"""Casos de evaluación: preguntas con lo que se espera de la respuesta."""

from __future__ import annotations

from pathlib import Path

from app.acceso.modelos import Rol
from app.asistente.graph.schemas import Intent
from pydantic import BaseModel, ConfigDict, Field

DATOS = Path(__file__).parent / "datos"


class Caso(BaseModel):
    """Una pregunta y sus criterios. Solo se evalúan los criterios que el caso declara."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    categoria: str
    pregunta: str
    rol: Rol = Rol.SUPERVISOR
    intencion: Intent | None = None
    herramientas: frozenset[str] = Field(default=frozenset(), description="Basta con que use una de ellas")
    cifras: tuple[str, ...] = ()
    contiene: tuple[str, ...] = ()
    no_contiene: tuple[str, ...] = ()
    cita: bool = False
    rechaza: bool = False
    necesita_indice: bool = Field(default=False, description="Requiere la base de conocimiento en Azure AI Search")


def cargar_casos(nombre: str) -> list[Caso]:
    """Casos de ``datos/<nombre>.jsonl``."""
    lineas = (DATOS / f"{nombre}.jsonl").read_text(encoding="utf-8").splitlines()
    return [Caso.model_validate_json(linea) for linea in lineas if linea.strip()]
