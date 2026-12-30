"""Chat con el asistente IA, valoraciones e historial."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .dependencias import ChatDep, Json, UsuarioDep
from .expedientes import CABECERAS_SSE

router = APIRouter(prefix="/v1", tags=["Asistente"])

HiloId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{8,64}$")]
_ESTADO_POR_ERROR = {
    "rate_limited": status.HTTP_429_TOO_MANY_REQUESTS,
    "forbidden": status.HTTP_403_FORBIDDEN,
    "unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
    "internal": status.HTTP_500_INTERNAL_SERVER_ERROR,
}


class Pregunta(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")
    debug: bool = Field(default=False, description="Agrega la traza del turno. Solo tiene efecto para supervisores.")


class Valoracion(BaseModel):
    turn_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    rating: Literal[-1, 1] = Field(description="1: útil; -1: no útil")
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/chat", summary="Pregunta al asistente, con respuesta en streaming")
async def preguntar(datos: Pregunta, usuario: UsuarioDep, chat: ChatDep) -> StreamingResponse:
    """Server-Sent Events: ``start``, ``status``, ``token``, ``citations``, ``done`` y ``error``."""

    async def generar() -> AsyncIterator[str]:
        async for evento in chat.responder(usuario, datos.message, datos.thread_id, detalle=datos.debug):
            yield f"event: {evento.tipo}\ndata: {json.dumps(evento.datos, ensure_ascii=False)}\n\n"

    return StreamingResponse(generar(), media_type="text/event-stream", headers=CABECERAS_SSE)


@router.post("/chat/invoke", summary="Pregunta al asistente, con la respuesta completa en un JSON")
async def preguntar_completo(datos: Pregunta, usuario: UsuarioDep, chat: ChatDep) -> Json:
    respuesta = await chat.responder_completo(usuario, datos.message, datos.thread_id, detalle=datos.debug)
    if codigo := _ESTADO_POR_ERROR.get(respuesta.get("error", {}).get("code")):
        raise HTTPException(codigo, respuesta["error"]["message"])
    return respuesta


@router.post("/feedback", status_code=status.HTTP_204_NO_CONTENT, summary="Valora una respuesta propia")
async def valorar(datos: Valoracion, usuario: UsuarioDep, chat: ChatDep) -> None:
    if not await chat.valorar(usuario, datos.turn_id, datos.rating, datos.comment):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Respuesta no encontrada")


@router.get("/threads/{hilo_id}/messages", summary="Mensajes de una conversación propia")
async def historial(hilo_id: HiloId, usuario: UsuarioDep, chat: ChatDep) -> Json:
    mensajes = await chat.historial(usuario, hilo_id)
    if mensajes is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Esa conversación no te pertenece")
    return {"thread_id": hilo_id, "messages": mensajes}


@router.delete("/threads/{hilo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Elimina una conversación propia")
async def eliminar(hilo_id: HiloId, usuario: UsuarioDep, chat: ChatDep) -> None:
    if not await chat.eliminar(usuario, hilo_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversación no encontrada")
