"""Dobles HTTP de Gemini y Groq: leen los documentos sintéticos y devuelven su contenido esperado."""

from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache
from typing import Any

import httpx
from app.expedientes.pdf import PdfInvalido, inspeccionar
from app.expedientes.valores import hoy_lima

from tests.documentos import CLAVES, crear_caso


@lru_cache
def _esperados() -> tuple[dict[str, Any], dict[str, Any]]:
    """Lectura esperada de cada documento, por huella del PDF (Gemini) y por su texto (Groq)."""
    por_huella: dict[str, Any] = {}
    por_texto: dict[str, Any] = {}
    for documento in (d for clave in CLAVES for d in crear_caso(clave, hoy_lima()).documentos if d.esperado is not None):
        por_huella[hashlib.sha256(documento.pdf).hexdigest()] = documento.esperado
        try:
            por_texto[inspeccionar(documento.pdf).texto_paginado()] = documento.esperado
        except PdfInvalido:
            continue
    return por_huella, por_texto


class LectorDePruebas:
    """Transporte HTTP que responde por ambos proveedores. ``fallas`` define con qué error responde cada uno."""

    def __init__(self) -> None:
        self.fallas: dict[str, httpx.Response] = {}

    def __call__(self, solicitud: httpx.Request) -> httpx.Response:
        proveedor = "gemini" if "generativelanguage" in solicitud.url.host else "groq"
        if falla := self.fallas.get(proveedor):
            return httpx.Response(falla.status_code, content=falla.content, headers={"content-type": "application/json"})
        cuerpo = json.loads(solicitud.content)
        return _responder_gemini(cuerpo) if proveedor == "gemini" else _responder_groq(cuerpo)


def _lectura(esperado: dict[str, Any], esquema: dict[str, Any]) -> str:
    """Clasificación o extracción, según el esquema pedido."""
    if "tipo" in esquema["properties"]:
        datos = {"tipo": esperado["tipo"], "confianza": esperado.get("confianza_tipo", 0.98), "motivo": esperado.get("motivo", "Título del documento.")}
    else:
        datos = {"campos": esperado["campos"], "observaciones": esperado.get("observaciones", [])}
    return json.dumps(datos, ensure_ascii=False)


def _responder_gemini(cuerpo: dict[str, Any]) -> httpx.Response:
    pdf = base64.b64decode(cuerpo["contents"][0]["parts"][0]["inline_data"]["data"])
    esperado = _esperados()[0][hashlib.sha256(pdf).hexdigest()]
    texto = _lectura(esperado, cuerpo["generationConfig"]["responseJsonSchema"])
    candidato = {"content": {"parts": [{"text": texto}]}, "finishReason": "STOP"}
    return httpx.Response(200, json={"candidates": [candidato], "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 120}})


def _responder_groq(cuerpo: dict[str, Any]) -> httpx.Response:
    contenido = cuerpo["messages"][1]["content"]
    esperado = next(e for texto, e in _esperados()[1].items() if texto and texto in contenido)
    mensaje = {"role": "assistant", "content": _lectura(esperado, cuerpo["response_format"]["json_schema"]["schema"])}
    uso = {"prompt_tokens": 1200, "completion_tokens": 150, "total_tokens": 1350}
    return httpx.Response(200, json={"choices": [{"index": 0, "finish_reason": "stop", "message": mensaje}], "usage": uso})
