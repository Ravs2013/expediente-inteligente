"""Dependencias del grafo: modelos, prompts, herramientas, recuperador y guardrails.

El grafo recibe un ``Dependencias`` en lugar de crear sus clientes; las pruebas entregan dobles sin cambiar el grafo.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, Protocol

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ModelFallbackMiddleware, ToolCallLimitMiddleware, ToolRetryMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from ..acceso.modelos import Usuario
from ..config import Settings
from ..modelos.chat import crear_cadena
from ..modelos.salida_estructurada import SalidaEstructurada
from ..prompting import CatalogoPrompts, catalogo_de
from .graph.schemas import GradeResult, GroundednessVerdict, RewrittenQuery, RouteDecision
from .guardrails.input_guard import InputGuard
from .guardrails.prompt_guard import PromptGuard
from .herramientas import cargar_herramientas
from .rag.retriever import Retriever, crear_retriever

log = logging.getLogger("expediente.asistente.dependencias")

MAX_TOKENS_RAPIDO = 1500
INTENTOS_AL_ARRANCAR = 5  # el gateway puede estar arrancando a la vez que la API


@dataclass(frozen=True)
class ContextoTurno:
    """Contexto de ejecución de LangGraph. No se guarda en el checkpoint."""

    usuario: Usuario


class ModeloEstructurado[T: BaseModel](Protocol):
    """Contrato de ``SalidaEstructurada`` que usan los nodos."""

    async def ainvoke(self, entrada: Any, *, contexto: Any = None) -> T: ...


class GatewayNoDisponible(RuntimeError):
    """El gateway MCP no entregó sus herramientas."""


class AgenteDatos:
    """Agente de datos que se arma cuando el gateway entrega sus herramientas.

    Si el gateway no responde al arrancar la API, se vuelve a intentar en cada consulta de datos: mientras tanto el asistente
    atiende con la base de conocimiento, y se recupera sin reiniciar.
    """

    def __init__(self, cargar: Callable[..., Awaitable[list[BaseTool]]], armar: Callable[[list[BaseTool]], Any]) -> None:
        self._cargar = cargar
        self._armar = armar
        self._agente: Any = None
        self._bloqueo = asyncio.Lock()

    async def conectar(self, *, intentos: int = 1) -> None:
        """Pide las herramientas y arma el agente. Lanza ``GatewayNoDisponible`` si no se puede."""
        async with self._bloqueo:
            if self._agente is not None:
                return
            try:
                self._agente = self._armar(await self._cargar(intentos=intentos))
            except Exception as exc:
                raise GatewayNoDisponible("El gateway MCP no entregó sus herramientas") from exc

    async def ainvoke(self, entrada: Any, **argumentos: Any) -> Any:
        if self._agente is None:
            await self.conectar()
        return await self._agente.ainvoke(entrada, **argumentos)


@dataclass(frozen=True)
class Dependencias:
    settings: Settings
    prompts: CatalogoPrompts
    chat: Runnable[Any, Any]  # síntesis
    rapido: Runnable[Any, Any]  # respuestas conversacionales
    router: ModeloEstructurado[RouteDecision]
    calificador: ModeloEstructurado[GradeResult]
    reescritor: ModeloEstructurado[RewrittenQuery]
    juez: ModeloEstructurado[GroundednessVerdict]
    agente_datos: Any  # agente de LangChain con las herramientas MCP, o AgenteDatos
    retriever: Retriever
    guardia: InputGuard

    async def cerrar(self) -> None:
        await self.retriever.cerrar()
        await self.guardia.cerrar()


def con_respaldos(modelos: Sequence[BaseChatModel]) -> Runnable[Any, Any]:
    """El primer modelo, con los demás como respaldo."""
    principal, *respaldos = modelos
    return principal.with_fallbacks(respaldos) if respaldos else principal


def crear_agente_datos(modelos: Sequence[BaseChatModel], herramientas: list[BaseTool], settings: Settings, prompts: CatalogoPrompts) -> Any:
    """Agente que obtiene datos con las herramientas de solo lectura del gateway, con límites de llamadas."""
    principal, *respaldos = modelos
    middleware: list[Any] = [
        ModelCallLimitMiddleware(run_limit=settings.agente_max_llamadas_modelo, exit_behavior="end"),
        ToolCallLimitMiddleware(run_limit=settings.agente_max_herramientas, exit_behavior="continue"),
        ToolRetryMiddleware(max_retries=2, backoff_factor=2.0, initial_delay=0.5),
    ]
    if respaldos:
        middleware.append(ModelFallbackMiddleware(*respaldos))
    return create_agent(
        principal,
        tools=herramientas,
        system_prompt=prompts["agente_datos"].sistema(max_herramientas=settings.agente_max_herramientas),
        middleware=middleware,
        context_schema=ContextoTurno,
        name="agente_datos_expedientes",
    )


async def crear_dependencias(settings: Settings) -> Dependencias:
    """Construye las dependencias reales a partir de la configuración."""
    prompts = catalogo_de(settings)
    chat = crear_cadena(settings, settings.modelo_chat, settings.modelo_chat_respaldo, settings.esfuerzo_chat)
    rapidos = crear_cadena(settings, settings.modelo_rapido, settings.modelo_rapido_respaldo, settings.esfuerzo_rapido, max_tokens=MAX_TOKENS_RAPIDO)
    reparaciones = settings.salida_reparaciones
    agente_datos = AgenteDatos(partial(cargar_herramientas, settings), partial(crear_agente_datos, chat, settings=settings, prompts=prompts))
    try:
        await agente_datos.conectar(intentos=INTENTOS_AL_ARRANCAR)
    except GatewayNoDisponible:
        log.exception("Gateway MCP no disponible: el asistente responde con la base de conocimiento hasta que vuelva")
    return Dependencias(
        settings=settings,
        prompts=prompts,
        chat=con_respaldos(chat),
        rapido=con_respaldos(rapidos),
        router=SalidaEstructurada(rapidos, RouteDecision, max_reparaciones=reparaciones),
        calificador=SalidaEstructurada(rapidos, GradeResult, max_reparaciones=reparaciones),
        reescritor=SalidaEstructurada(rapidos, RewrittenQuery, max_reparaciones=reparaciones),
        juez=SalidaEstructurada(rapidos, GroundednessVerdict, max_reparaciones=reparaciones),
        agente_datos=agente_datos,
        retriever=crear_retriever(settings),
        guardia=InputGuard(settings.max_caracteres_pregunta, PromptGuard.desde_settings(settings)),
    )
