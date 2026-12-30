"""Indicadores de la operación y estado de los componentes."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from typing import Annotated

import httpx
from fastapi import APIRouter, Query

from ..modelos.resiliencia import circuito
from .dependencias import Json, Servicios, ServiciosDep, UsuarioDep

router = APIRouter(prefix="/v1", tags=["Plataforma"])


class Situacion(StrEnum):
    DISPONIBLE = "disponible"
    NO_DISPONIBLE = "no_disponible"
    SIN_CONFIGURAR = "sin_configurar"


@router.get("/indicadores", summary="Indicadores de la operación")
async def indicadores(usuario: UsuarioDep, servicios: ServiciosDep, dias: Annotated[int, Query(ge=1, le=365)] = 30) -> Json:
    return {"dias": dias, **await servicios.expedientes.repo.indicadores(dias)}


@router.get("/plataforma", summary="Componentes, proveedores de IA y circuitos")
async def estado(usuario: UsuarioDep, servicios: ServiciosDep) -> Json:
    s = servicios.settings
    en_cola, gateway, llamadas = await asyncio.gather(
        servicios.expedientes.cola.longitud(), _gateway_responde(servicios), servicios.expedientes.repo.llamadas_recientes()
    )
    return {
        "componentes": [
            {"clave": "postgres", "nombre": "PostgreSQL", "estado": Situacion.DISPONIBLE},  # la sesión ya se validó contra la base
            {"clave": "cola", "nombre": "Cola de expedientes", "estado": _situacion(en_cola is not None), "en_cola": en_cola},
            {"clave": "gateway", "nombre": "Gateway MCP", "estado": _situacion(gateway)},
            {"clave": "asistente", "nombre": "Asistente IA", "estado": _configurado(servicios.chat is not None)},
            {"clave": "busqueda", "nombre": "Azure AI Search", "estado": _configurado(bool(s.azure_search_endpoint))},
        ],
        "modelos": {
            "extraccion": [s.modelo_extraccion, s.modelo_extraccion_respaldo],
            "asistente": [s.modelo_chat, s.modelo_chat_respaldo],
            "clasificacion_de_consultas": [s.modelo_rapido, s.modelo_rapido_respaldo],
        },
        "politica": {
            "intentos": s.llm_intentos_maximos,
            "umbral_circuito": s.circuito_umbral_fallos,
            "enfriamiento_s": s.circuito_enfriamiento_s,
        },
        "circuitos": [{**circuito(p).como_dict(), "con_clave": s.clave(p) is not None} for p in ("gemini", "groq")],
        "llamadas": llamadas,
    }


def _situacion(responde: bool) -> Situacion:
    return Situacion.DISPONIBLE if responde else Situacion.NO_DISPONIBLE


def _configurado(activo: bool) -> Situacion:
    """Componentes opcionales: la plataforma funciona sin ellos."""
    return Situacion.DISPONIBLE if activo else Situacion.SIN_CONFIGURAR


async def _gateway_responde(servicios: Servicios) -> bool:
    url = httpx.URL(servicios.settings.mcp_gateway_url).copy_with(path="/healthz")
    try:
        async with httpx.AsyncClient(timeout=3.0) as cliente:
            respuesta = await cliente.get(url)
    except httpx.HTTPError:
        return False
    return respuesta.is_success
