"""PDF original, corrección de campos y clasificación manual de los documentos."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field

from ..expedientes.dominio import TIPOS
from ..expedientes.servicio import NoEncontrado, OperacionInvalida
from .dependencias import ExpedientesDep, Json, OperadorDep
from .presentacion import presentar_detalle

router = APIRouter(prefix="/v1/documentos/{documento_id}", tags=["Documentos"])


class Correccion(BaseModel):
    valor: Any
    motivo: str | None = Field(default=None, max_length=300)


class Clasificacion(BaseModel):
    tipo: str


@router.get("/pdf", summary="PDF original", response_class=Response)
async def pdf(documento_id: str, usuario: OperadorDep, expedientes: ExpedientesDep) -> Response:
    """El acceso queda auditado. El rol auditor no abre los originales."""
    try:
        contenido = await expedientes.abrir_documento(documento_id, usuario)
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(contenido, media_type="application/pdf", headers={"Content-Disposition": "inline", "Cache-Control": "private, no-store"})


@router.put("/campos/{clave}", summary="Corrige un campo y recalcula la recomendación")
async def corregir(documento_id: str, clave: str, datos: Correccion, usuario: OperadorDep, expedientes: ExpedientesDep) -> Json:
    try:
        expediente_id = await expedientes.corregir_campo(documento_id, clave, datos.valor, datos.motivo, usuario)
        return presentar_detalle(await expedientes.detalle(expediente_id), usuario)
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.put("/tipo", status_code=status.HTTP_202_ACCEPTED, summary="Clasifica el documento a mano y vuelve a extraerlo")
async def reclasificar(documento_id: str, datos: Clasificacion, usuario: OperadorDep, expedientes: ExpedientesDep) -> Json:
    if datos.tipo not in TIPOS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tipo de documento no válido")
    try:
        return {"id": await expedientes.reclasificar(documento_id, datos.tipo, usuario)}
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except OperacionInvalida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
