"""Nodos del grafo y transiciones entre ellos."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.runtime import Runtime
from langgraph.types import Send

from ...expedientes.valores import LIMA
from ...modelos.salida_estructurada import ErrorSalidaEstructurada
from ...observabilidad import METRICAS
from ...prompting import respuestas
from ..dependencias import ContextoTurno, Dependencias, GatewayNoDisponible
from ..guardrails.output_policy import sanear
from .evidence import SIN_GATEWAY, datos_no_disponibles, extraer_evidencia, sin_acceso, texto_de
from .sources import ReportePresupuesto, ajustar_a_presupuesto, construir_fuentes, extraer_citas, formatear_fuentes
from .state import AgentState

log = logging.getLogger("expediente.asistente.graph")

MAX_REDACCIONES = 2
MAX_CARACTERES_FRAGMENTO = 1200
MAX_CARACTERES_NOTAS = 1500
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

type Actualizacion = dict[str, Any]
type Ejecucion = Runtime[ContextoTurno]
type Paso = Literal["router", "data", "knowledge", "synthesis", "verification"]


def ahora_lima() -> str:
    """Fecha y hora de Lima en un formato que el modelo interpreta sin ambigüedad."""
    ahora = datetime.now(LIMA)
    return f"{_DIAS[ahora.weekday()]} {ahora:%d/%m/%Y %H:%M} (ISO {ahora:%Y-%m-%d})"


def formatear_historial(mensajes: list[AnyMessage], turnos: int = 3) -> str:
    """Últimos turnos de la conversación, sin el mensaje actual y recortados para el prompt."""
    previos = [m for m in mensajes[:-1] if isinstance(m, HumanMessage | AIMessage) and texto_de(m).strip()]
    lineas = [f"{'Usuario' if isinstance(m, HumanMessage) else 'Asistente'}: {texto_de(m)[:600]}" for m in previos[-turnos * 2 :]]
    return "\n".join(lineas) or "(sin historial)"


def _estado(runtime: Ejecucion, paso: Paso, mensaje: str) -> None:
    """Avisa al cliente en qué paso va el turno."""
    runtime.stream_writer({"step": paso, "message": mensaje})


def _registrar_presupuesto(etapa: str, reporte: ReportePresupuesto) -> None:
    for accion, fuentes in (("recortada", reporte.recortadas), ("descartada", reporte.descartadas)):
        if fuentes:
            METRICAS.contexto_recortado.add(len(fuentes), {"etapa": etapa, "accion": accion})


class Nodos:
    """Cada método es un nodo: recibe el estado del turno y devuelve los campos que actualiza."""

    def __init__(self, deps: Dependencias) -> None:
        self._deps = deps
        self._prompts = deps.prompts
        self._settings = deps.settings

    # ------------------------------------------------------------------ entrada
    async def guard_input(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Revisa la pregunta y reinicia los campos del turno; ``messages`` se conserva."""
        pregunta = texto_de(state["messages"][-1])
        resultado = await self._deps.guardia.revisar(pregunta)
        if resultado.motivo:
            METRICAS.bloqueos.add(1, {"motivo": resultado.motivo, "etapa": "entrada"})
        return {
            "question": pregunta,
            "standalone_question": pregunta,
            "blocked_reason": resultado.motivo,
            "route": {},
            "evidence": [],
            "data_notes": "",
            "documents": [],
            "rag_query": "",
            "rag_attempts": 0,
            "sources": [],
            "draft": "",
            "synth_attempts": 0,
            "synth_feedback": "",
            "answer": "",
            "citations": [],
            "output_check": {},
        }

    async def router(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Clasifica la consulta y la reescribe para entenderse sin el historial."""
        _estado(runtime, "router", "Analizando tu pregunta")
        usuario = runtime.context.usuario
        mensajes = self._prompts["router"].mensajes(
            ahora=ahora_lima(),
            nombre=usuario.nombre,
            rol=usuario.rol.value,
            historial=formatear_historial(state["messages"]),
            pregunta=state["question"],
        )
        decision = await self._deps.router.ainvoke(mensajes)
        motivo = None if decision.policy_flag == "ninguno" else decision.policy_flag
        if motivo:
            METRICAS.bloqueos.add(1, {"motivo": motivo, "etapa": "router"})
        return {"route": decision.model_dump(), "blocked_reason": motivo, "standalone_question": decision.standalone_question or state["question"]}

    # ------------------------------------------------------------------ fuentes
    async def data_agent(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Obtiene los datos con las herramientas MCP."""
        _estado(runtime, "data", "Consultando expedientes e indicadores")
        entidades = {k: v for k, v in state["route"]["entities"].items() if v}
        tarea = self._prompts["agente_datos"].usuario(
            ahora=ahora_lima(),
            consulta=state["standalone_question"],
            entidades=json.dumps(entidades, ensure_ascii=False) if entidades else "ninguna",
        )
        try:
            resultado = await self._deps.agente_datos.ainvoke({"messages": [HumanMessage(tarea)]}, context=runtime.context, config={"recursion_limit": 30})
        except GatewayNoDisponible:
            log.warning("Consulta de datos sin gateway MCP")
            return {"evidence": [SIN_GATEWAY], "data_notes": ""}
        mensajes = resultado["messages"]
        notas = texto_de(mensajes[-1]) if isinstance(mensajes[-1], AIMessage) else ""
        return {"evidence": extraer_evidencia(mensajes), "data_notes": notas[:MAX_CARACTERES_NOTAS]}

    async def rag_retrieve(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Busca en la base de conocimiento y descarta los fragmentos con inyección indirecta."""
        _estado(runtime, "knowledge", "Buscando en la base de conocimiento")
        consulta = state.get("rag_query") or state["standalone_question"]
        fragmentos = await self._deps.retriever.buscar(consulta, runtime.context.usuario, self._settings.recuperacion_finales * 2)
        atacados = await self._deps.guardia.documentos_atacados([f.content for f in fragmentos])
        limpios = [f.como_dict() for f, atacado in zip(fragmentos, atacados, strict=True) if not atacado]
        if descartados := len(fragmentos) - len(limpios):
            METRICAS.bloqueos.add(descartados, {"motivo": "inyeccion_indirecta", "etapa": "rag"})
            log.warning("Fragmentos descartados por inyección indirecta", extra={"cantidad": descartados})
        return {"documents": limpios, "rag_query": consulta}

    async def rag_grade(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Conserva los fragmentos que ayudan a responder la pregunta."""
        documentos = state["documents"]
        if not documentos:
            return {"documents": []}
        fragmentos = "\n\n".join(f"[{d['id']}] {d['title']}\n{d['content'][:MAX_CARACTERES_FRAGMENTO]}" for d in documentos)
        mensajes = self._prompts["calificador"].mensajes(pregunta=state["standalone_question"], fragmentos=fragmentos)
        try:
            veredicto = await self._deps.calificador.ainvoke(mensajes, contexto={"ids_permitidos": {d["id"] for d in documentos}})
        except ErrorSalidaEstructurada:
            log.warning("Calificador sin salida válida: se conservan los fragmentos mejor ordenados")
            utiles = documentos
        else:
            utiles = [d for d in documentos if d["id"] in veredicto.relevant_ids]
        METRICAS.fragmentos.record(len(utiles))
        return {"documents": utiles[: self._settings.recuperacion_finales]}

    async def rag_rewrite(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Reformula la búsqueda cuando la primera no encontró fragmentos útiles."""
        anterior = state["rag_query"]
        mensajes = self._prompts["reescritura"].mensajes(pregunta=state["standalone_question"], anterior=anterior)
        intentos = state["rag_attempts"] + 1
        try:
            nueva = await self._deps.reescritor.ainvoke(mensajes, contexto={"anterior": anterior})
        except ErrorSalidaEstructurada:
            log.warning("Reescritura sin salida válida: se repite la consulta anterior")
            return {"rag_attempts": intentos}
        return {"rag_query": nueva.query, "rag_attempts": intentos}

    # ------------------------------------------------------------------ respuesta
    async def synthesize(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Redacta la respuesta con las fuentes numeradas, dentro del presupuesto de contexto."""
        _estado(runtime, "synthesis", "Redactando la respuesta")
        intentos = state["synth_attempts"] + 1
        fuentes, reporte = ajustar_a_presupuesto(
            construir_fuentes(state["evidence"], state["documents"]), self._settings.sintesis_max_tokens, self._settings.sintesis_max_tokens_fuente
        )
        _registrar_presupuesto("sintesis", reporte)
        if not fuentes:
            return {"draft": _texto_sin_fuentes(state["evidence"]), "sources": [], "synth_attempts": intentos}
        usuario = runtime.context.usuario
        mensajes = self._prompts["sintesis"].mensajes(
            ahora=ahora_lima(),
            nombre=usuario.nombre,
            rol=usuario.rol.value,
            correccion=state["synth_feedback"],
            historial=formatear_historial(state["messages"], turnos=2),
            pregunta=state["standalone_question"],
            notas=state["data_notes"],
            fuentes=formatear_fuentes(fuentes),
        )
        borrador = await self._deps.chat.ainvoke(mensajes)
        return {"draft": texto_de(borrador), "sources": fuentes, "synth_attempts": intentos, "output_check": {"presupuesto": asdict(reporte)}}

    async def guard_output(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Sanea la respuesta y verifica que esté fundamentada en las fuentes."""
        fuentes = state["sources"]
        respuesta, eventos = sanear(state["draft"], _dominios_citables(fuentes))
        for evento, cantidad in eventos.items():
            METRICAS.saneamientos.add(cantidad, {"evento": evento})
        revision: dict[str, Any] = {**state["output_check"], "saneamientos": eventos}
        if not respuesta:
            return {"answer": respuestas.SIN_INFORMACION, "citations": [], "output_check": revision}
        if not fuentes or not self._settings.verificar_fundamentacion:
            return {"answer": respuesta, "citations": extraer_citas(respuesta, fuentes), "output_check": revision}

        _estado(runtime, "verification", "Verificando la respuesta con las fuentes")
        para_juez, reporte = ajustar_a_presupuesto(fuentes, self._settings.juez_max_tokens, self._settings.juez_max_tokens_fuente)
        _registrar_presupuesto("juez", reporte)
        mensajes = self._prompts["fundamentacion"].mensajes(fuentes=formatear_fuentes(para_juez), respuesta=respuesta)
        try:
            veredicto = await self._deps.juez.ainvoke(mensajes)
        except ErrorSalidaEstructurada:
            log.warning("Juez de fundamentación sin salida válida: la respuesta se entrega con una nota")
            fundamentada = False
        else:
            METRICAS.fundamentacion.record(veredicto.score)
            revision["fundamentacion"] = veredicto.model_dump()
            fundamentada = veredicto.grounded
            if not fundamentada and state["synth_attempts"] < MAX_REDACCIONES:
                return {"answer": "", "output_check": revision, "synth_feedback": "; ".join(veredicto.unsupported_claims)}
        if not fundamentada:
            respuesta = f"{respuesta}\n\n{respuestas.NOTA_SIN_VERIFICAR}"
        return {"answer": respuesta, "citations": extraer_citas(respuesta, fuentes), "output_check": revision}

    # ------------------------------------------------------------------ cierre
    async def finalize(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Agrega la respuesta aprobada a la conversación."""
        return {"messages": [AIMessage(state["answer"])]}

    async def refuse(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Rechazo por los guardrails de entrada o por la política que detectó el router."""
        return _respuesta_directa(respuestas.rechazo(state["blocked_reason"], self._settings.max_caracteres_pregunta))

    async def direct_reply(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Saludos y preguntas sobre el asistente; texto fijo si la consulta está fuera de alcance."""
        if state["route"]["intent"] == "fuera_de_alcance":
            return _respuesta_directa(respuestas.FUERA_DE_ALCANCE)
        mensajes = self._prompts["conversacional"].mensajes(nombre=runtime.context.usuario.nombre, pregunta=state["question"])
        texto, _ = sanear(texto_de(await self._deps.rapido.ainvoke(mensajes)))
        return _respuesta_directa(texto or respuestas.RESPUESTA_DIRECTA_VACIA)

    async def clarify(self, state: AgentState, runtime: Ejecucion) -> Actualizacion:
        """Pide al usuario el dato que falta para responder."""
        return _respuesta_directa(state["route"]["clarification_question"] or respuestas.ACLARACION_GENERICA)


def _respuesta_directa(texto: str) -> Actualizacion:
    return {"answer": texto, "citations": [], "messages": [AIMessage(texto)]}


def _texto_sin_fuentes(evidencia: list[dict[str, Any]]) -> str:
    if sin_acceso(evidencia):
        return respuestas.SIN_ACCESO
    return respuestas.DATOS_NO_DISPONIBLES if datos_no_disponibles(evidencia) else respuestas.SIN_INFORMACION


def _dominios_citables(fuentes: list[dict[str, Any]]) -> set[str]:
    """Dominios de las fuentes de la respuesta: sus enlaces se conservan."""
    return {dominio for f in fuentes if (dominio := (urlparse(str(f["ref"])).hostname or "").lower())}


# ------------------------------------------------------------------ transiciones
def despues_de_guardia_entrada(state: AgentState) -> str:
    return "refuse" if state["blocked_reason"] else "router"


def despues_de_router(state: AgentState) -> str | list[Send]:
    ruta = state["route"]
    if state["blocked_reason"]:
        return "refuse"
    if ruta["needs_clarification"]:
        return "clarify"
    match ruta["intent"]:
        case "conversacional" | "fuera_de_alcance":
            return "direct_reply"
        case "normativa":
            return "rag"
        case "mixto":
            return [Send("data_agent", state), Send("rag", state)]
        case _:
            return "data_agent"


def despues_de_calificar(state: AgentState) -> str:
    return "rag_rewrite" if not state["documents"] and state["rag_attempts"] < 1 else "fin"


def despues_de_guardia_salida(state: AgentState) -> str:
    return "finalize" if state["answer"] else "synthesize"
