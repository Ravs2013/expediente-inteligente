"""Solicitudes a los proveedores para leer documentos, con respuesta JSON según un esquema.

- Gemini recibe el PDF completo por su API nativa ``generateContent``: lee texto e imagen.
- Groq recibe el texto del PDF, o las páginas como imágenes si el modelo es de visión.

Si un modelo no admite el esquema en la solicitud, se cambia al modo JSON con el esquema escrito en el prompt, y el cliente
lo recuerda para las siguientes llamadas.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from ...config import Settings
from ...modelos.errores import ErrorProveedor, TipoError
from .esquemas import Esquema

log = logging.getLogger("expediente.extraccion.clientes")

MAX_TOKENS_SALIDA = 4000
_BLOQUE_CODIGO = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
_FINALES_BLOQUEADOS = frozenset({"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"})
_ESQUEMA_NO_ADMITIDO = ("schema", "response_format", "responsejsonschema", "unknown name", "invalid json payload")


@dataclass(frozen=True)
class RespuestaJson:
    """Objeto que devolvió el modelo y los tokens que consumió."""

    datos: dict[str, Any]
    tokens_entrada: int | None = None
    tokens_salida: int | None = None


class _ClienteJson:
    """Base común: transporte y recuerdo de los modelos que no admiten esquemas."""

    proveedor: str

    def __init__(self, http: httpx.AsyncClient, settings: Settings) -> None:
        self._http = http
        self._url = settings.base_url(self.proveedor)
        self._clave = settings.clave(self.proveedor) or ""
        self._sin_esquema: set[str] = set()

    def _cabeceras(self) -> dict[str, str]:
        raise NotImplementedError

    async def _enviar(self, ruta: str, modelo: str, crear_cuerpo: Any) -> dict[str, Any]:
        """Envía la solicitud con el esquema y, si el modelo lo rechaza, la repite en modo JSON."""
        con_esquema = modelo not in self._sin_esquema
        respuesta = await self._http.post(f"{self._url}{ruta}", json=crear_cuerpo(con_esquema), headers=self._cabeceras())
        if con_esquema and respuesta.status_code == 400 and _rechaza_esquema(respuesta.text):
            log.info("El modelo no admite el esquema de salida: se usa el modo JSON", extra={"proveedor": self.proveedor, "modelo": modelo})
            self._sin_esquema.add(modelo)
            respuesta = await self._http.post(f"{self._url}{ruta}", json=crear_cuerpo(False), headers=self._cabeceras())
        respuesta.raise_for_status()
        cuerpo: dict[str, Any] = respuesta.json()
        return cuerpo

    def _error(self, tipo: TipoError, modelo: str, detalle: str) -> ErrorProveedor:
        return ErrorProveedor(tipo, self.proveedor, modelo, detalle)

    def _leer_json(self, texto: str, modelo: str) -> dict[str, Any]:
        bloque = _BLOQUE_CODIGO.match(texto.strip())
        try:
            datos = json.loads(bloque[1] if bloque else texto)
        except json.JSONDecodeError as exc:
            raise self._error(TipoError.RESPUESTA_INVALIDA, modelo, f"JSON inválido: {exc.msg}") from exc
        if not isinstance(datos, dict):
            raise self._error(TipoError.RESPUESTA_INVALIDA, modelo, "La respuesta no es un objeto JSON")
        return datos


class ClienteGemini(_ClienteJson):
    proveedor = "gemini"

    def _cabeceras(self) -> dict[str, str]:
        return {"x-goog-api-key": self._clave}

    async def leer_pdf(self, modelo: str, sistema: str, usuario: str, pdf: bytes, esquema: Esquema) -> RespuestaJson:
        archivo = {"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(pdf).decode()}}

        def cuerpo(con_esquema: bool) -> dict[str, Any]:
            configuracion: dict[str, Any] = {"temperature": 0, "responseMimeType": "application/json"}
            if con_esquema:
                configuracion["responseJsonSchema"] = esquema
            return {
                "systemInstruction": {"parts": [{"text": sistema if con_esquema else _con_esquema_escrito(sistema, esquema)}]},
                "contents": [{"role": "user", "parts": [archivo, {"text": usuario}]}],
                "generationConfig": configuracion,
            }

        respuesta = await self._enviar(f"/models/{modelo}:generateContent", modelo, cuerpo)
        uso = respuesta.get("usageMetadata") or {}
        return RespuestaJson(self._leer_json(self._texto(respuesta, modelo), modelo), uso.get("promptTokenCount"), uso.get("candidatesTokenCount"))

    def _texto(self, respuesta: dict[str, Any], modelo: str) -> str:
        if bloqueo := (respuesta.get("promptFeedback") or {}).get("blockReason"):
            raise self._error(TipoError.CONTENIDO_BLOQUEADO, modelo, f"Solicitud bloqueada: {bloqueo}")
        candidatos = respuesta.get("candidates") or []
        if not candidatos:
            raise self._error(TipoError.RESPUESTA_INVALIDA, modelo, "La respuesta no tiene candidatos")
        final = candidatos[0].get("finishReason")
        if final in _FINALES_BLOQUEADOS:
            raise self._error(TipoError.CONTENIDO_BLOQUEADO, modelo, f"Respuesta detenida: {final}")
        partes = (candidatos[0].get("content") or {}).get("parts") or []
        texto = "".join(p.get("text", "") for p in partes if not p.get("thought"))
        if not texto.strip():
            tipo = TipoError.DEMASIADO_GRANDE if final == "MAX_TOKENS" else TipoError.RESPUESTA_INVALIDA
            raise self._error(tipo, modelo, f"Respuesta vacía (finishReason={final})")
        return texto


class ClienteGroq(_ClienteJson):
    proveedor = "groq"

    def _cabeceras(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._clave}"}

    async def leer_texto(self, modelo: str, sistema: str, usuario: str, esquema: Esquema) -> RespuestaJson:
        return await self._completar(modelo, sistema, usuario, esquema)

    async def leer_imagenes(self, modelo: str, sistema: str, usuario: str, imagenes: list[bytes], esquema: Esquema) -> RespuestaJson:
        urls = [f"data:image/jpeg;base64,{base64.b64encode(i).decode()}" for i in imagenes]
        contenido = [{"type": "text", "text": usuario}, *({"type": "image_url", "image_url": {"url": u}} for u in urls)]
        return await self._completar(modelo, sistema, contenido, esquema)

    async def _completar(self, modelo: str, sistema: str, contenido: Any, esquema: Esquema) -> RespuestaJson:
        def cuerpo(con_esquema: bool) -> dict[str, Any]:
            formato: dict[str, Any] = {"type": "json_object"}
            if con_esquema:
                formato = {"type": "json_schema", "json_schema": {"name": "documento", "schema": esquema, "strict": True}}
            solicitud: dict[str, Any] = {
                "model": modelo,
                "temperature": 0,
                "max_completion_tokens": MAX_TOKENS_SALIDA,
                "response_format": formato,
                "messages": [
                    {"role": "system", "content": sistema if con_esquema else _con_esquema_escrito(sistema, esquema)},
                    {"role": "user", "content": contenido},
                ],
            }
            if "gpt-oss" in modelo:
                solicitud["reasoning_effort"] = "low"
            return solicitud

        respuesta = await self._enviar("/chat/completions", modelo, cuerpo)
        opciones = respuesta.get("choices") or [{}]
        texto = (opciones[0].get("message") or {}).get("content") or ""
        if not texto.strip():
            raise self._error(TipoError.RESPUESTA_INVALIDA, modelo, "Respuesta vacía")
        uso = respuesta.get("usage") or {}
        return RespuestaJson(self._leer_json(texto, modelo), uso.get("prompt_tokens"), uso.get("completion_tokens"))


def _con_esquema_escrito(sistema: str, esquema: Esquema) -> str:
    return f"{sistema}\n\nResponde solo con un objeto JSON que cumpla este esquema:\n{json.dumps(esquema, ensure_ascii=False)}"


def _rechaza_esquema(texto: str) -> bool:
    """El 400 se debe al formato pedido, y no a la clave ni a una respuesta que no cumplió el esquema."""
    texto = texto.lower()
    if "api key" in texto or "api_key" in texto or "json_validate_failed" in texto:
        return False
    return any(marca in texto for marca in _ESQUEMA_NO_ADMITIDO)
