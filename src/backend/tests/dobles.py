"""Dobles de prueba: modelos, recuperador, almacenamiento y proveedores HTTP."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from app.acceso.modelos import Rol, Usuario
from app.asistente.dependencias import Dependencias, crear_agente_datos
from app.asistente.graph.schemas import GradeResult, GroundednessVerdict, RewrittenQuery, RouteDecision
from app.asistente.guardrails.input_guard import InputGuard
from app.asistente.rag.retriever import Fragmento
from app.asistente.repositorio import Turno
from app.config import Settings
from app.modelos.chat import ChatCompatible
from app.prompting import cargar_catalogo
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool, tool
from pydantic import Field, SecretStr

ANALISTA = Usuario("ana", "Ana Analista", Rol.ANALISTA, "Back office créditos", "solicitud-1")
SUPERVISOR = Usuario("sofia", "Sofía Supervisora", Rol.SUPERVISOR, None, "solicitud-2")
AUDITOR = Usuario("aldo", "Aldo Auditor", Rol.AUDITOR, None, "solicitud-3")


def crear_settings(**valores: Any) -> Settings:
    """Configuración aislada del entorno, con claves de prueba para ambos proveedores."""
    base = {"gemini_api_key": "clave-gemini", "groq_api_key": "clave-groq", "sal_seudonimos": "sal", "jwt_signing_key": "x" * 40}
    return Settings(_env_file=None, **{**base, **valores})


# ------------------------------------------------------------------ modelos de chat
type Guion = Callable[[list[BaseMessage]], AIMessage]


class ModeloGuionado(BaseChatModel):
    """Modelo de chat que responde lo que decide una función y guarda lo que recibió."""

    guion: Guion
    recibidos: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "guionado"

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.recibidos.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.guion(list(messages)))])

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self


class SalidaFija:
    """Doble de ``SalidaEstructurada``: entrega respuestas en orden (la última se repite) y registra cada llamada."""

    def __init__(self, *respuestas: Any) -> None:
        self._respuestas = list(respuestas)
        self.llamadas: list[tuple[Any, Any]] = []

    async def ainvoke(self, entrada: Any, *, contexto: Any = None) -> Any:
        self.llamadas.append((entrada, contexto))
        respuesta = self._respuestas.pop(0) if len(self._respuestas) > 1 else self._respuestas[0]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def llamar_herramienta(nombre: str, notas: str = "Notas del analista.") -> Guion:
    """Guion del agente de datos: llama a una herramienta y termina con sus notas."""

    def guion(mensajes: list[BaseMessage]) -> AIMessage:
        if any(isinstance(m, ToolMessage) for m in mensajes):
            return AIMessage(notas)
        return AIMessage("", tool_calls=[{"name": nombre, "args": {}, "id": "llamada-1", "type": "tool_call"}])

    return guion


@tool
def estadisticas_expedientes() -> str:
    """Indicadores agregados de los expedientes."""
    return json.dumps({"grupos": [{"grupo": "Compra de deuda", "expedientes": 6}]})


# ------------------------------------------------------------------ asistente
class RecuperadorFijo:
    def __init__(self, *resultados: list[Fragmento]) -> None:
        self._resultados = list(resultados)
        self.consultas: list[tuple[str, str]] = []

    async def buscar(self, consulta: str, usuario: Usuario, limite: int) -> list[Fragmento]:
        self.consultas.append((consulta, usuario.id))
        return self._resultados.pop(0) if self._resultados else []

    async def cerrar(self) -> None:
        return None


FRAGMENTO = Fragmento(
    id="doc-1",
    title="Reclamos",
    content="El plazo de respuesta de un reclamo es de 15 días hábiles.",
    doc_type="normativa",
    source_uri="https://www.gob.pe/reclamos.pdf",
    puntaje=3.1,
)


class Asistente:
    """Dependencias del grafo con dobles, y acceso a lo que recibió cada uno."""

    def __init__(
        self,
        ruta: RouteDecision,
        *,
        respuesta: str = "Hay 6 expedientes [1].",
        veredictos: Sequence[Any] = (GroundednessVerdict(grounded=True, score=5),),
        recuperador: RecuperadorFijo | None = None,
        calificacion: Any = None,
        herramientas: list[BaseTool] | None = None,
        conversacional: str = "Hola, puedo ayudarte con los expedientes.",
        **settings: Any,
    ) -> None:
        herramientas = herramientas or [estadisticas_expedientes]
        configuracion = crear_settings(**settings)
        prompts = cargar_catalogo()
        self.chat = ModeloGuionado(guion=lambda _: AIMessage(respuesta))
        self.router = SalidaFija(ruta)
        self.calificador = SalidaFija(calificacion or GradeResult(relevant_ids=["doc-1"]))
        self.reescritor = SalidaFija(RewrittenQuery(query="plazo legal de atención de reclamos"))
        self.juez = SalidaFija(*veredictos)
        self.recuperador = recuperador or RecuperadorFijo()
        self.deps = Dependencias(
            settings=configuracion,
            prompts=prompts,
            chat=self.chat,
            rapido=ModeloGuionado(guion=lambda _: AIMessage(conversacional)),
            router=self.router,
            calificador=self.calificador,
            reescritor=self.reescritor,
            juez=self.juez,
            agente_datos=crear_agente_datos([ModeloGuionado(guion=llamar_herramienta(herramientas[0].name))], herramientas, configuracion, prompts),
            retriever=self.recuperador,
            guardia=InputGuard(configuracion.max_caracteres_pregunta),
        )


class ConversacionesEnMemoria:
    """Repositorio de conversaciones para las pruebas unitarias."""

    def __init__(self) -> None:
        self.hilos: dict[str, str] = {}
        self.turnos: dict[str, Turno] = {}
        self.valoraciones: dict[str, tuple[int, str | None]] = {}
        self.evaluaciones: dict[str, dict[str, Any]] = {}

    async def reclamar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        return self.hilos.setdefault(hilo_id, usuario_hash) == usuario_hash

    async def guardar_turno(self, turno: Turno) -> None:
        self.turnos[turno.turno_id] = turno

    async def valorar(self, turno_id: str, usuario_hash: str, valor: int, comentario: str | None) -> bool:
        turno = self.turnos.get(turno_id)
        if turno is None or turno.usuario_hash != usuario_hash:
            return False
        self.valoraciones[turno_id] = (valor, comentario)
        return True

    async def eliminar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        if self.hilos.get(hilo_id) != usuario_hash:
            return False
        del self.hilos[hilo_id]
        return True

    async def turnos_por_evaluar(self, limite: int) -> list[dict[str, Any]]:
        return [vars(t) for t in self.turnos.values() if t.muestreado and t.turno_id not in self.evaluaciones][:limite]

    async def guardar_evaluacion(self, turno_id: str, evaluacion: dict[str, Any]) -> None:
        self.evaluaciones[turno_id] = evaluacion

    async def eliminar_anteriores(self, dias: int) -> list[str]:
        return []


# ------------------------------------------------------------------ proveedores HTTP
def completar(mensaje: dict[str, Any], modelo: str = "modelo") -> httpx.Response:
    """Respuesta de ``/chat/completions``."""
    opcion = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **mensaje}}
    uso = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    return httpx.Response(200, json={"id": "c1", "object": "chat.completion", "created": 0, "model": modelo, "choices": [opcion], "usage": uso})


def crear_chat(proveedor: str, responder: Callable[[httpx.Request], httpx.Response]) -> ChatCompatible:
    """``ChatCompatible`` cuyo transporte responde con una función."""
    return ChatCompatible(
        proveedor=proveedor,
        model="modelo",
        api_key=SecretStr("clave"),
        base_url=f"https://{proveedor}.test/v1",
        max_retries=0,
        max_completion_tokens=800,
        disable_streaming=True,
        http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(responder)),
    )
