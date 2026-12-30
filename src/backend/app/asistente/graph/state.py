"""Estado del grafo durante un turno.

``messages`` se acumula entre turnos y lo persiste el checkpointer. Los demás campos se reinician en ``guard_input``.
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    question: str  # pregunta original
    standalone_question: str  # reescrita para entenderse sin el historial
    blocked_reason: str | None  # motivo de rechazo de los guardrails o de la política
    route: dict[str, Any]  # RouteDecision
    evidence: list[dict[str, Any]]  # resultados de herramientas MCP
    data_notes: str  # notas del agente de datos
    documents: list[dict[str, Any]]  # fragmentos de la base de conocimiento
    rag_query: str
    rag_attempts: int
    sources: list[dict[str, Any]]  # fuentes numeradas entregadas a la síntesis
    draft: str
    synth_attempts: int
    synth_feedback: str  # afirmaciones sin respaldo que debe corregir la segunda redacción
    answer: str  # respuesta aprobada
    citations: list[dict[str, Any]]
    output_check: dict[str, Any]
