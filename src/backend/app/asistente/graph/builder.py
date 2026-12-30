"""Ensamblado del grafo.

Un turno pasa por ``guard_input`` y ``router``. Según la intención, consulta datos (``data_agent``), la base de conocimiento
(``rag``) o ambos en paralelo; luego ``synthesize`` redacta y ``guard_output`` verifica la respuesta, que se redacta una
segunda vez si no está fundamentada. Los rechazos, aclaraciones y saludos terminan sin consultar fuentes.

El diagrama está en ``docs/arquitectura.md``.
"""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ...modelos.resiliencia import en_contexto
from ..dependencias import ContextoTurno, Dependencias
from .nodes import Nodos, despues_de_calificar, despues_de_guardia_entrada, despues_de_guardia_salida, despues_de_router
from .state import AgentState

type Grafo = CompiledStateGraph[Any, ContextoTurno, Any, Any]

AGENTE_TIMEOUT_S = 90
TERMINALES = ("finalize", "refuse", "direct_reply", "clarify")


class SalidaRag(TypedDict, total=False):
    """Claves que devuelve el subgrafo RAG. Al ser solo las suyas, puede correr en paralelo con ``data_agent``."""

    documents: list[dict[str, Any]]
    rag_query: str
    rag_attempts: int


def _con_operacion(fn: Callable[..., Awaitable[dict[str, Any]]]) -> Callable[..., Awaitable[dict[str, Any]]]:
    """Etiqueta las llamadas a modelos del nodo con su nombre (``obs.llamadas_modelo.operacion``)."""

    @functools.wraps(fn)
    async def nodo(*args: Any, **kwargs: Any) -> dict[str, Any]:
        with en_contexto(operacion=fn.__name__):
            return await fn(*args, **kwargs)

    return nodo


def _crear_subgrafo_rag(nodos: Nodos) -> Grafo:
    """Recuperación, calificación y, si no hay fragmentos útiles, una reescritura de la consulta."""
    grafo = StateGraph(AgentState, context_schema=ContextoTurno, output_schema=SalidaRag)
    for nodo in (nodos.rag_retrieve, nodos.rag_grade, nodos.rag_rewrite):
        grafo.add_node(nodo.__name__, _con_operacion(nodo))
    grafo.add_edge(START, "rag_retrieve")
    grafo.add_edge("rag_retrieve", "rag_grade")
    grafo.add_conditional_edges("rag_grade", despues_de_calificar, {"rag_rewrite": "rag_rewrite", "fin": END})
    grafo.add_edge("rag_rewrite", "rag_retrieve")
    return grafo.compile(name="rag")


def crear_grafo(deps: Dependencias, checkpointer: BaseCheckpointSaver[Any] | None = None) -> Grafo:
    """Grafo completo del asistente. El checkpointer conserva la conversación entre turnos."""
    nodos = Nodos(deps)
    grafo = StateGraph(AgentState, context_schema=ContextoTurno)
    for nodo in (nodos.guard_input, nodos.router, nodos.synthesize, nodos.guard_output, nodos.finalize, nodos.refuse, nodos.direct_reply, nodos.clarify):
        grafo.add_node(nodo.__name__, _con_operacion(nodo))
    grafo.add_node("data_agent", _con_operacion(nodos.data_agent), timeout=AGENTE_TIMEOUT_S)
    grafo.add_node("rag", _crear_subgrafo_rag(nodos))

    grafo.add_edge(START, "guard_input")
    grafo.add_conditional_edges("guard_input", despues_de_guardia_entrada, ["refuse", "router"])
    grafo.add_conditional_edges("router", despues_de_router, ["refuse", "clarify", "direct_reply", "rag", "data_agent"])
    grafo.add_edge("data_agent", "synthesize")
    grafo.add_edge("rag", "synthesize")
    grafo.add_edge("synthesize", "guard_output")
    grafo.add_conditional_edges("guard_output", despues_de_guardia_salida, ["finalize", "synthesize"])
    for terminal in TERMINALES:
        grafo.add_edge(terminal, END)
    return grafo.compile(checkpointer=checkpointer, name="asistente_expedientes")
