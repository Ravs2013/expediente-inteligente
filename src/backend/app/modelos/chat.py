"""Modelos de chat de Gemini y Groq para LangChain, por su API compatible con OpenAI (ADR 0003).

``ChatCompatible`` resuelve lo que ``ChatOpenAI`` no cubre con estos proveedores:

- Gemini exige que cada llamada a herramienta regrese con su firma de pensamiento (``extra_content.google.thought_signature``),
  que LangChain descarta: se guarda en el ``AIMessage`` y se repone en la siguiente solicitud.
- Groq rechaza ``messages[].name``, que LangChain envía con el nombre del agente y de cada herramienta.
- ``reasoning_effort`` admite valores distintos en cada familia de modelos.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from ..config import Settings
from .referencia import ModeloRef, modelos_con_clave
from .resiliencia import Tokens, llamar

log = logging.getLogger("expediente.modelos.chat")

# Valor que documenta Google para una llamada a herramienta que no generó Gemini (por ejemplo, del modelo de respaldo).
FIRMA_OMITIR_VALIDACION = "skip_thought_signature_validator"
_CLAVE_FIRMAS = "firmas_gemini"


def esfuerzo_compatible(ref: ModeloRef, esfuerzo: str) -> str | None:
    """Nivel de razonamiento que admite el modelo, o ``None`` si no es configurable."""
    modelo = ref.modelo.lower()
    if ref.proveedor == "gemini":
        return esfuerzo if modelo.startswith("gemini") else None
    if "gpt-oss" in modelo:
        return "low" if esfuerzo == "minimal" else esfuerzo
    return None


class ChatCompatible(ChatOpenAI):
    """``ChatOpenAI`` para Gemini y Groq, con reintentos tipados y circuito."""

    proveedor: str

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict[str, Any]:
        payload: dict[str, Any] = super()._get_request_payload(input_, stop=stop, **kwargs)
        mensajes = payload["messages"]
        for mensaje in mensajes:
            mensaje.pop("name", None)
        if self.proveedor == "gemini":
            if "max_completion_tokens" in payload:
                payload["max_tokens"] = payload.pop("max_completion_tokens")
            originales = self._convert_input(input_).to_messages()
            firmas = {k: v for m in originales if isinstance(m, AIMessage) for k, v in m.additional_kwargs.get(_CLAVE_FIRMAS, {}).items()}
            reponer_firmas(mensajes, firmas)
        return payload

    async def _agenerate(self, messages: Any, stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        generar = super()._agenerate
        return await llamar(self.proveedor, self.model_name, lambda: generar(messages, stop=stop, run_manager=run_manager, **kwargs), tokens=_tokens_de_chat)

    def _create_chat_result(self, response: Any, generation_info: dict[str, Any] | None = None) -> ChatResult:
        resultado = super()._create_chat_result(response, generation_info)
        if self.proveedor == "gemini":
            for generacion, firmas in zip(resultado.generations, leer_firmas(response), strict=False):
                if firmas:
                    generacion.message.additional_kwargs[_CLAVE_FIRMAS] = firmas
        return resultado


def leer_firmas(respuesta: Any) -> list[dict[str, str]]:
    """Por cada opción de la respuesta, las firmas de pensamiento según el id de la llamada a herramienta."""
    datos = respuesta if isinstance(respuesta, dict) else respuesta.model_dump(warnings=False)
    salida = []
    for opcion in datos.get("choices") or []:
        llamadas = (opcion.get("message") or {}).get("tool_calls") or []
        firmas = {ll.get("id"): ((ll.get("extra_content") or {}).get("google") or {}).get("thought_signature") for ll in llamadas}
        salida.append({id_: firma for id_, firma in firmas.items() if id_ and firma})
    return salida


def reponer_firmas(mensajes: list[dict[str, Any]], firmas: dict[str, str]) -> None:
    """Agrega la firma a las llamadas a herramientas de cada mensaje del asistente.

    Gemini valida la primera llamada de cada mensaje: si no tiene firma, se usa el valor que omite la validación.
    """
    for mensaje in mensajes:
        if mensaje.get("role") != "assistant":
            continue
        for posicion, llamada in enumerate(mensaje.get("tool_calls") or []):
            firma = firmas.get(llamada.get("id")) or (FIRMA_OMITIR_VALIDACION if posicion == 0 else None)
            if firma:
                llamada["extra_content"] = {"google": {"thought_signature": firma}}


def _tokens_de_chat(resultado: ChatResult) -> Tokens:
    uso = getattr(resultado.generations[0].message, "usage_metadata", None) or {}
    return uso.get("input_tokens"), uso.get("output_tokens")


def _url_compatible(settings: Settings, proveedor: str) -> str:
    base = settings.base_url(proveedor)
    return f"{base}/openai/" if proveedor == "gemini" else base


def crear_modelo(settings: Settings, ref: ModeloRef, esfuerzo: str, *, max_tokens: int | None = None) -> ChatCompatible:
    """Modelo de chat para ``ref``. Los reintentos los hace ``modelos.resiliencia``, no el SDK."""
    clave = settings.clave(ref.proveedor)
    if clave is None:
        raise ValueError(f"El proveedor de {ref} no tiene clave configurada")
    return ChatCompatible(
        proveedor=ref.proveedor,
        model=ref.modelo,
        api_key=SecretStr(clave),
        base_url=_url_compatible(settings, ref.proveedor),
        timeout=settings.llm_timeout_s,
        max_retries=0,
        max_completion_tokens=max_tokens or settings.max_tokens_respuesta,
        reasoning_effort=esfuerzo_compatible(ref, esfuerzo),
        disable_streaming=True,
    )


def crear_cadena(settings: Settings, principal: str, respaldo: str | None, esfuerzo: str, *, max_tokens: int | None = None) -> list[BaseChatModel]:
    """Modelos con clave para una función, en orden de preferencia. Lanza ``ValueError`` si no hay ninguno."""
    refs = modelos_con_clave(settings, principal, respaldo)
    if not refs:
        raise ValueError(f"Ningún modelo tiene clave configurada ({principal}, {respaldo or 'sin respaldo'})")
    log.info("Modelos configurados", extra={"modelos": [str(r) for r in refs], "esfuerzo": esfuerzo})
    return [crear_modelo(settings, ref, esfuerzo, max_tokens=max_tokens) for ref in refs]
