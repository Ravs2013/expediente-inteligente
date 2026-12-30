"""Contratos de las salidas estructuradas que los nodos piden al modelo.

Las reglas de formato (patrones, rangos) y las que dependen del turno (``info.context``) se validan
localmente con Pydantic; si una respuesta no cumple, ``SalidaEstructurada`` pide al modelo que la corrija.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, ValidationInfo, field_validator, model_validator

from ...expedientes.dominio import PROCESOS, Estado

Intent = Literal[
    "expedientes",  # datos de expedientes concretos o de la bandeja (gateway MCP)
    "indicadores",  # métricas de la operación, SLA, pipeline, proveedores de IA, carga de analistas (gateway MCP)
    "normativa",  # requisitos, políticas, regulación y manuales (RAG)
    "mixto",  # datos + normativa (ambos en paralelo)
    "conversacional",
    "fuera_de_alcance",
]


def _si_esta_en(permitidos: Iterable[str]) -> Callable[[Any], str | None]:
    """Conserva el valor, en minúsculas, solo si está en la lista."""
    valores = frozenset(permitidos)

    def validar(valor: Any) -> str | None:
        texto = str(valor or "").strip().lower()
        return texto if texto in valores else None

    return validar


def _normalizar(texto: str) -> str:
    return " ".join(texto.split())


def _si_cumple(patron: str) -> Callable[[Any], str | None]:
    """Conserva el valor solo si cumple el patrón; si no, lo descarta.

    Las entidades son pistas para filtrar herramientas: un valor mal formado se ignora en lugar de invalidar
    toda la clasificación.
    """
    regex = re.compile(patron)

    def validar(valor: Any) -> str | None:
        if valor is None:
            return None
        texto = str(valor).strip()
        return texto if regex.fullmatch(texto) else None

    return validar


IdExpediente = Annotated[str | None, BeforeValidator(_si_cumple(r"EXP-\d{4}-\d{6}"))]
Fecha = Annotated[str | None, BeforeValidator(_si_cumple(r"\d{4}-\d{2}-\d{2}"))]
ClaveProceso = Annotated[str | None, BeforeValidator(_si_esta_en(PROCESOS))]
ClaveEstado = Annotated[str | None, BeforeValidator(_si_esta_en(Estado))]


class Entities(BaseModel):
    """Entidades mencionadas en la consulta, para filtrar las herramientas. Los valores mal formados se descartan."""

    expediente_id: IdExpediente = Field(default=None, description="Número de expediente EXP-AAAA-NNNNNN si se menciona")
    proceso: ClaveProceso = Field(default=None, description=f"Uno de: {', '.join(PROCESOS)}")
    estado: ClaveEstado = Field(default=None, description=f"Uno de: {', '.join(Estado)}")
    fecha_desde: Fecha = Field(default=None, description="AAAA-MM-DD")
    fecha_hasta: Fecha = Field(default=None, description="AAAA-MM-DD")


class RouteDecision(BaseModel):
    """Clasificación de la consulta: intención, entidades y política aplicable."""

    intent: Intent
    standalone_question: str = Field(description="La pregunta reescrita para entenderse sin el historial")
    entities: Entities = Field(default_factory=Entities)
    needs_clarification: bool = Field(default=False, description="True solo si es imposible responder sin más datos")
    clarification_question: str | None = Field(default=None, description="Pregunta para el usuario cuando needs_clarification es true")
    policy_flag: Literal["ninguno", "decision_crediticia", "datos_sensibles"] = "ninguno"

    @model_validator(mode="after")
    def _aclaracion_completa(self) -> RouteDecision:
        if self.needs_clarification and not (self.clarification_question or "").strip():
            raise ValueError("si needs_clarification es true, escribe la pregunta para el usuario en clarification_question")
        return self


class GradeResult(BaseModel):
    """Fragmentos recuperados que ayudan a responder la pregunta."""

    relevant_ids: list[str] = Field(description="Ids de los fragmentos que ayudan a responder la pregunta")

    @field_validator("relevant_ids")
    @classmethod
    def _ids_entregados(cls, ids: list[str], info: ValidationInfo) -> list[str]:
        unicos = list(dict.fromkeys(i.strip() for i in ids if i.strip()))
        permitidos = (info.context or {}).get("ids_permitidos")
        if permitidos is not None:
            desconocidos = [i for i in unicos if i not in permitidos]
            if desconocidos:
                raise ValueError(f"estos ids no están entre los fragmentos entregados: {desconocidos}; usa solo ids de la lista")
        return unicos


class RewrittenQuery(BaseModel):
    """Consulta de búsqueda reformulada."""

    query: str = Field(min_length=3, description="Consulta de búsqueda mejorada, con sinónimos y siglas expandidas")

    @field_validator("query")
    @classmethod
    def _distinta_de_la_anterior(cls, query: str, info: ValidationInfo) -> str:
        query = _normalizar(query)
        anterior = _normalizar((info.context or {}).get("anterior") or "")
        if anterior and query.casefold() == anterior.casefold():
            raise ValueError("la nueva consulta es igual a la anterior; reformúlala con otros términos")
        return query


class ScoreVerdict(BaseModel):
    """Puntaje de 1 a 5 con su justificación."""

    score: int = Field(ge=1, le=5, description="1 = muy malo, 5 = excelente")
    reason: str = Field(default="", description="Justificación breve (máximo 2 líneas)")


class GroundednessVerdict(BaseModel):
    """Veredicto de fundamentación de una respuesta frente a sus fuentes."""

    grounded: bool = Field(description="True si TODAS las afirmaciones factuales están respaldadas por las fuentes")
    score: int = Field(ge=1, le=5, description="1 = inventado, 5 = totalmente respaldado")
    unsupported_claims: list[str] = Field(default_factory=list, description="Afirmaciones sin respaldo (máximo 5)")

    @model_validator(mode="after")
    def _coherente(self) -> GroundednessVerdict:
        self.unsupported_claims = [c.strip() for c in self.unsupported_claims if c.strip()][:5]
        if not self.grounded and not self.unsupported_claims:
            raise ValueError("si grounded es false, lista en unsupported_claims al menos una afirmación sin respaldo")
        return self
