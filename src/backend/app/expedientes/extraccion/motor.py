"""Lectura de documentos con la cadena de proveedores configurada."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from ...config import Settings
from ...modelos.errores import ErrorProveedor, SinProveedorDisponible, TipoError
from ...modelos.referencia import ModeloRef, leer_modelo, modelos_con_clave
from ...modelos.resiliencia import Paso, RespuestaCadena, con_respaldo
from ...prompting import CatalogoPrompts, PromptRenderizado
from ..dominio import TIPO_OTRO, TIPOS, TipoDocumento
from ..pdf import InfoPdf, renderizar_paginas
from . import esquemas
from .clientes import ClienteGemini, ClienteGroq, RespuestaJson
from .esquemas import Esquema
from .evidencia import leer_confianza, normalizar_campos, verificar_evidencia

Modo = Literal["pdf", "texto", "imagen"]
MAX_OBSERVACIONES = 8


@dataclass(frozen=True)
class Lectura:
    """Resultado de clasificar o extraer un documento y quién lo produjo."""

    datos: dict[str, Any]
    proveedor: str
    modelo: str
    modo: Modo
    respaldo: bool
    errores: list[dict[str, Any]] = field(default_factory=list)

    def procedencia(self) -> dict[str, Any]:
        """Datos del proveedor que se guardan con el evento."""
        return {"proveedor": self.proveedor, "modelo": self.modelo, "respaldo": self.respaldo, "modo": self.modo, "errores": self.errores}


@dataclass(frozen=True)
class _Solicitud:
    """Lo que hay que pedir sobre un documento, para cualquier proveedor."""

    pdf: bytes
    info: InfoPdf
    esquema: Esquema
    prompt: Callable[[Modo], PromptRenderizado]


class MotorExtraccion:
    def __init__(self, settings: Settings, prompts: CatalogoPrompts, http: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._prompts = prompts
        self._http = http or httpx.AsyncClient(timeout=httpx.Timeout(settings.extraccion_timeout_s, connect=10.0))
        self._gemini = ClienteGemini(self._http, settings)
        self._groq = ClienteGroq(self._http, settings)
        self._modelos = modelos_con_clave(settings, settings.modelo_extraccion, settings.modelo_extraccion_respaldo)
        self._vision = leer_modelo(settings.modelo_vision_respaldo)

    def proveedores(self) -> list[dict[str, str]]:
        """Modelos en uso, en orden de preferencia."""
        return [{"proveedor": m.proveedor, "modelo": m.modelo} for m in self._modelos]

    async def cerrar(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ operaciones
    async def clasificar(self, pdf: bytes, info: InfoPdf) -> Lectura:
        """Tipo de documento, con su confianza y el motivo."""
        plantilla = self._prompts["clasificacion_documento"]
        tipos = [{"clave": t.clave, "nombre": t.nombre, "descripcion": t.descripcion} for t in TIPOS.values()]
        solicitud = _Solicitud(pdf, info, esquemas.CLASIFICACION, lambda modo: plantilla.render(tipos=tipos, modo=modo, texto=_texto(info, modo)))
        respuesta = await self._leer("clasificacion", solicitud)
        crudo = respuesta.valor.datos
        datos = {
            "tipo": crudo.get("tipo") if crudo.get("tipo") in TIPOS else TIPO_OTRO,
            "confianza": leer_confianza(crudo.get("confianza")),
            "motivo": str(crudo.get("motivo") or "")[:300],
        }
        return self._lectura(respuesta, datos, info)

    async def extraer(self, pdf: bytes, info: InfoPdf, tipo: TipoDocumento) -> Lectura:
        """Campos del documento con su evidencia verificada, y las observaciones del modelo."""
        plantilla = self._prompts["extraccion_campos"]
        campos = [{"clave": c.clave, "etiqueta": c.etiqueta, "tipo": c.tipo, "ayuda": c.ayuda} for c in tipo.campos]
        solicitud = _Solicitud(
            pdf,
            info,
            esquemas.de_extraccion(tipo),
            lambda modo: plantilla.render(tipo_nombre=tipo.nombre, tipo_descripcion=tipo.descripcion, campos=campos, modo=modo, texto=_texto(info, modo)),
        )
        respuesta = await self._leer("extraccion", solicitud)
        extraidos = normalizar_campos(tipo, respuesta.valor.datos.get("campos") or {})
        datos = {
            "campos": extraidos,
            "sin_evidencia": verificar_evidencia(tipo, extraidos, info),
            "observaciones": [str(o)[:300] for o in respuesta.valor.datos.get("observaciones") or [] if o][:MAX_OBSERVACIONES],
        }
        return self._lectura(respuesta, datos, info)

    # ------------------------------------------------------------------ cadena de proveedores
    async def _leer(self, operacion: str, solicitud: _Solicitud) -> RespuestaCadena[RespuestaJson]:
        if not self._modelos:
            raise SinProveedorDisponible(operacion, [ErrorProveedor(TipoError.SIN_CLAVE, "ninguno", "ninguno")])
        return await con_respaldo(operacion, [self._paso(modelo, solicitud) for modelo in self._modelos])

    def _paso(self, modelo: ModeloRef, solicitud: _Solicitud) -> Paso[RespuestaJson]:
        if modelo.proveedor == "gemini":
            return _crear_paso(modelo, lambda: self._con_pdf(modelo, solicitud))
        if solicitud.info.tiene_texto:
            return _crear_paso(modelo, lambda: self._con_texto(modelo, solicitud))
        vision = self._vision or modelo
        return _crear_paso(vision, lambda: self._con_imagenes(vision, solicitud))

    async def _con_pdf(self, modelo: ModeloRef, solicitud: _Solicitud) -> RespuestaJson:
        prompt = solicitud.prompt("pdf")
        return await self._gemini.leer_pdf(modelo.modelo, prompt.sistema, prompt.usuario or "", solicitud.pdf, solicitud.esquema)

    async def _con_texto(self, modelo: ModeloRef, solicitud: _Solicitud) -> RespuestaJson:
        prompt = solicitud.prompt("texto")
        return await self._groq.leer_texto(modelo.modelo, prompt.sistema, prompt.usuario or "", solicitud.esquema)

    async def _con_imagenes(self, modelo: ModeloRef, solicitud: _Solicitud) -> RespuestaJson:
        if self._vision is None:
            raise ErrorProveedor(
                TipoError.SOLICITUD_INVALIDA,
                modelo.proveedor,
                modelo.modelo,
                "El PDF es un escaneo sin texto y no hay un modelo de visión de respaldo (MODELO_VISION_RESPALDO).",
            )
        prompt = solicitud.prompt("imagen")
        imagenes = await asyncio.to_thread(renderizar_paginas, solicitud.pdf)
        return await self._groq.leer_imagenes(modelo.modelo, prompt.sistema, prompt.usuario or "", imagenes, solicitud.esquema)

    @staticmethod
    def _lectura(respuesta: RespuestaCadena[RespuestaJson], datos: dict[str, Any], info: InfoPdf) -> Lectura:
        modo: Modo = "pdf" if respuesta.proveedor == "gemini" else "texto" if info.tiene_texto else "imagen"
        return Lectura(datos, respuesta.proveedor, respuesta.modelo, modo, respuesta.respaldo, [e.como_dict() for e in respuesta.errores])


def _crear_paso(modelo: ModeloRef, fn: Callable[[], Any]) -> Paso[RespuestaJson]:
    return Paso(modelo.proveedor, modelo.modelo, fn, lambda r: (r.tokens_entrada, r.tokens_salida))


def _texto(info: InfoPdf, modo: Modo) -> str:
    return info.texto_paginado() if modo == "texto" else ""
