"""Ejecuta un turno de chat: dueño del hilo, grafo, eventos para el cliente, costo, métricas y registro."""

from __future__ import annotations

import logging
import random
import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver

from ..acceso.modelos import Rol, Usuario
from ..limites import VentanaDeslizante
from ..modelos.errores import ErrorProveedor
from ..modelos.precios import Consumo, estimar
from ..modelos.resiliencia import ContextoLlamada, fijar_contexto
from ..modelos.salida_estructurada import ErrorSalidaEstructurada
from ..observabilidad import METRICAS
from ..prompting import respuestas
from .dependencias import ContextoTurno, Dependencias
from .graph.builder import Grafo, crear_grafo
from .graph.evidence import texto_de
from .guardrails.pii import redact
from .repositorio import RepositorioConversaciones, Turno

log = logging.getLogger("expediente.asistente")

LIMITE_RECURSION = 40
CARACTERES_POR_TROZO = 48


@dataclass(frozen=True)
class Evento:
    """Evento del flujo de respuesta (Server-Sent Events)."""

    tipo: Literal["start", "status", "token", "citations", "done", "error"]
    datos: dict[str, Any]


class ServicioChat:
    def __init__(
        self,
        deps: Dependencias,
        repo: RepositorioConversaciones,
        checkpointer: BaseCheckpointSaver[Any],
        *,
        sal: str,
        trazador: Any | None = None,
    ) -> None:
        self._deps = deps
        self._repo = repo
        self._checkpointer = checkpointer
        self._grafo: Grafo = crear_grafo(deps, checkpointer)
        self._sal = sal
        self._trazador = trazador
        self._limite = VentanaDeslizante(deps.settings.preguntas_por_minuto)
        self._version_prompts = deps.prompts.huella()

    # ------------------------------------------------------------------ turno
    async def responder(self, usuario: Usuario, pregunta: str, hilo_id: str | None = None, *, detalle: bool = False) -> AsyncIterator[Evento]:
        """Ejecuta un turno y emite sus eventos. ``detalle`` agrega la traza del turno y solo aplica a supervisores."""
        usuario_hash = usuario.seudonimo(self._sal)
        hilo_id, turno_id = hilo_id or uuid.uuid4().hex, uuid.uuid4().hex
        if not self._limite.permitir(usuario_hash):
            yield _error("rate_limited", "Hiciste muchas consultas en poco tiempo. Espera un minuto e inténtalo de nuevo.")
            return
        if not await self._repo.reclamar_hilo(hilo_id, usuario_hash):
            yield _error("forbidden", "Esa conversación no te pertenece.")
            return

        inicio = time.perf_counter()
        fijar_contexto(ContextoLlamada(origen="chat", hilo_id=hilo_id, turno_id=turno_id, usuario_hash=usuario_hash))
        yield Evento("start", {"thread_id": hilo_id, "turn_id": turno_id})
        uso = UsageMetadataCallbackHandler()
        config: RunnableConfig = {
            "configurable": {"thread_id": hilo_id},
            "callbacks": [uso, *([self._trazador] if self._trazador else [])],
            "recursion_limit": LIMITE_RECURSION,
            "run_name": "turno_asistente",
            "metadata": {"turn_id": turno_id, "rol": usuario.rol.value, "version_prompts": self._version_prompts},
        }
        try:
            entrada = {"messages": [HumanMessage(pregunta)]}
            async for dato in self._grafo.astream(entrada, config, context=ContextoTurno(usuario), stream_mode="custom"):
                yield Evento("status", dato)
            estado = (await self._grafo.aget_state(config)).values
        except Exception as exc:
            log.exception("El turno falló", extra={"turno_id": turno_id})
            METRICAS.turnos.add(1, {"estado": "error", "rol": usuario.rol.value})
            yield _error_del_turno(exc, usuario.request_id)
            return

        respuesta = estado["answer"] or respuestas.SIN_INFORMACION
        for trozo in _trozos(respuesta):
            yield Evento("token", {"text": trozo})
        yield Evento("citations", {"citations": estado["citations"]})

        turno = self._crear_turno(turno_id, hilo_id, usuario_hash, usuario.rol, pregunta, respuesta, estado, estimar(uso.usage_metadata), inicio)
        self._medir(turno, uso)
        try:
            await self._repo.guardar_turno(turno)
        except Exception:
            log.exception("No se pudo registrar el turno", extra={"turno_id": turno_id})
        fin: dict[str, Any] = {"turn_id": turno_id, "thread_id": hilo_id, "latency_ms": turno.latencia_ms}
        if detalle and usuario.rol is Rol.SUPERVISOR:
            fin["debug"] = _detalle(estado, turno)
        yield Evento("done", fin)

    async def responder_completo(self, usuario: Usuario, pregunta: str, hilo_id: str | None = None, *, detalle: bool = False) -> dict[str, Any]:
        """El mismo turno en un solo objeto, para integraciones y evaluaciones."""
        salida: dict[str, Any] = {"answer": "", "citations": []}
        async for evento in self.responder(usuario, pregunta, hilo_id, detalle=detalle):
            match evento.tipo:
                case "token":
                    salida["answer"] += evento.datos["text"]
                case "error":
                    salida["error"] = evento.datos
                case "start" | "citations" | "done":
                    salida.update(evento.datos)
        return salida

    def _crear_turno(
        self,
        turno_id: str,
        hilo_id: str,
        usuario_hash: str,
        rol: Rol,
        pregunta: str,
        respuesta: str,
        estado: dict[str, Any],
        consumo: Consumo,
        inicio: float,
    ) -> Turno:
        fuentes = estado["sources"]
        muestrear = bool(fuentes) and random.random() < self._deps.settings.evaluacion_muestra  # noqa: S311 - muestreo
        return Turno(
            turno_id=turno_id,
            hilo_id=hilo_id,
            usuario_hash=usuario_hash,
            rol=rol.value,
            intencion=estado["route"].get("intent"),
            pregunta=redact(pregunta)[0],
            respuesta=redact(respuesta)[0],
            latencia_ms=int((time.perf_counter() - inicio) * 1000),
            version_prompts=self._version_prompts,
            herramientas=[
                {"tool": e["tool"], "args": e["args"], "status": e["status"], "error_type": (e.get("error") or {}).get("tipo")} for e in estado["evidence"]
            ],
            contexto=[{"n": f["n"], "titulo": f["titulo"], "contenido": redact(f["contenido"][:1500])[0]} for f in fuentes] if muestrear else None,
            citas=len(estado["citations"]),
            tokens_entrada=consumo.tokens_entrada,
            tokens_salida=consumo.tokens_salida,
            costo_usd=consumo.costo_usd,
            motivo_bloqueo=estado["blocked_reason"],
        )

    @staticmethod
    def _medir(turno: Turno, uso: UsageMetadataCallbackHandler) -> None:
        intencion = "bloqueada" if turno.motivo_bloqueo else turno.intencion or "sin_clasificar"
        atributos = {"estado": "ok", "rol": turno.rol, "intencion": intencion}
        METRICAS.turnos.add(1, atributos)
        METRICAS.latencia.record(turno.latencia_ms, atributos)
        METRICAS.costo.add(turno.costo_usd, {"rol": turno.rol})
        for modelo, consumo in uso.usage_metadata.items():
            METRICAS.tokens.add(consumo["input_tokens"], {"modelo": modelo, "tipo": "entrada"})
            METRICAS.tokens.add(consumo["output_tokens"], {"modelo": modelo, "tipo": "salida"})
        log.info(
            "Turno atendido",
            extra={"turno_id": turno.turno_id, "intencion": intencion, "latencia_ms": turno.latencia_ms, "costo_usd": turno.costo_usd},
        )

    # ------------------------------------------------------------------ conversaciones
    async def historial(self, usuario: Usuario, hilo_id: str) -> list[dict[str, str]] | None:
        """Mensajes de una conversación propia, o ``None`` si pertenece a otro usuario."""
        if not await self._repo.reclamar_hilo(hilo_id, usuario.seudonimo(self._sal)):
            return None
        estado = await self._grafo.aget_state({"configurable": {"thread_id": hilo_id}})
        return [
            {"role": "user" if isinstance(m, HumanMessage) else "assistant", "content": texto_de(m)}
            for m in estado.values.get("messages", [])
            if isinstance(m, HumanMessage | AIMessage)
        ]

    async def valorar(self, usuario: Usuario, turno_id: str, valor: int, comentario: str | None) -> bool:
        guardada = await self._repo.valorar(turno_id, usuario.seudonimo(self._sal), valor, redact(comentario)[0] if comentario else None)
        if guardada:
            METRICAS.valoraciones.add(1, {"valor": str(valor)})
        return guardada

    async def eliminar(self, usuario: Usuario, hilo_id: str) -> bool:
        """Elimina una conversación propia y su estado (derecho de cancelación, Ley N.° 29733)."""
        eliminado = await self._repo.eliminar_hilo(hilo_id, usuario.seudonimo(self._sal))
        if eliminado:
            await self._checkpointer.adelete_thread(hilo_id)
        return eliminado

    async def cerrar(self) -> None:
        await self._deps.cerrar()


def _error(codigo: str, mensaje: str, **extra: Any) -> Evento:
    return Evento("error", {"code": codigo, "message": mensaje, **extra})


def _error_del_turno(exc: Exception, request_id: str) -> Evento:
    """Distingue una caída de los proveedores, que suele ser pasajera, de un fallo propio."""
    if isinstance(exc, ErrorProveedor) or (isinstance(exc, ErrorSalidaEstructurada) and exc.sin_respuesta):
        return _error("unavailable", "Los proveedores de IA no responden en este momento. Vuelve a preguntar en unos minutos.", request_id=request_id)
    return _error("internal", "Ocurrió un error al procesar tu consulta. Ya quedó registrado.", request_id=request_id)


def _trozos(texto: str) -> list[str]:
    """Divide la respuesta ya verificada en trozos de palabras completas, para mostrarla de forma progresiva."""
    trozos, actual = [], ""
    for parte in re.split(r"(\s+)", texto):
        actual += parte
        if len(actual) >= CARACTERES_POR_TROZO:
            trozos.append(actual)
            actual = ""
    return [*trozos, actual] if actual else trozos


def _detalle(estado: dict[str, Any], turno: Turno) -> dict[str, Any]:
    """Traza del turno para supervisores y evaluaciones."""
    return {
        "intent": turno.intencion,
        "standalone_question": estado["standalone_question"],
        "blocked_reason": turno.motivo_bloqueo,
        "tool_calls": turno.herramientas,
        "contexts": [f["contenido"] for f in estado["sources"]],
        "output_check": estado["output_check"],
        "usage": {"input_tokens": turno.tokens_entrada, "output_tokens": turno.tokens_salida, "cost_usd": turno.costo_usd},
    }
