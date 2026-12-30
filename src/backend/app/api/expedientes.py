"""Bandeja, ingreso, detalle, línea de tiempo en vivo y decisión de los expedientes."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..expedientes.dominio import ACCIONES_FINALES, EN_PIPELINE, PROCESOS, TIPOS, Estado, Etapa
from ..expedientes.recepcion import Archivo, NuevoExpediente, SolicitudInvalida
from ..expedientes.servicio import NoEncontrado, OperacionInvalida
from .dependencias import ExpedientesDep, Json, OperadorDep, ServiciosDep, SupervisorDep, UsuarioDep
from .presentacion import presentar_detalle, presentar_lista

router = APIRouter(prefix="/v1", tags=["Expedientes"])

CABECERAS_SSE = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
DURACION_MAXIMA_SSE_S = 600.0
INTERVALO_SSE_S = 0.6
ESPERA_FINAL_S = 4.0  # tiempo sin eventos nuevos, con el pipeline terminado, para cerrar el flujo


@router.get("/catalogos", summary="Etapas, procesos, tipos de documento y límites de carga")
async def catalogos(usuario: UsuarioDep, servicios: ServiciosDep) -> Json:
    s = servicios.settings
    return {
        "etapas": [{"clave": e.value, "nombre": e.nombre} for e in Etapa],
        "procesos": [
            {"clave": p.clave, "nombre": p.nombre, "descripcion": p.descripcion, "documentos": [TIPOS[t].nombre for t in p.documentos]}
            for p in PROCESOS.values()
        ],
        "tipos": [
            {"clave": t.clave, "nombre": t.nombre, "campos": [{"clave": c.clave, "etiqueta": c.etiqueta, "tipo": c.tipo} for c in t.campos]}
            for t in TIPOS.values()
        ],
        "acciones": ACCIONES_FINALES,
        "limites": {"documentos": s.max_documentos_por_expediente, "mb_por_documento": s.max_mb_por_documento},
    }


@router.get("/expedientes", summary="Bandeja de expedientes")
async def listar(
    usuario: UsuarioDep,
    expedientes: ExpedientesDep,
    estado: Annotated[list[Estado] | None, Query(description="Se puede repetir para incluir varios estados")] = None,
    proceso: str | None = None,
    q: Annotated[str | None, Query(max_length=60, description="Número de expediente o cliente")] = None,
) -> Json:
    filas = await expedientes.repo.listar(estados=estado, proceso=proceso, texto=(q or "").strip() or None)
    return {"expedientes": presentar_lista(filas, usuario)}


@router.get("/expedientes/resumen", summary="Indicadores de la bandeja")
async def resumen(usuario: UsuarioDep, expedientes: ExpedientesDep) -> Json:
    return {**await expedientes.repo.resumen(), "en_cola": await expedientes.cola.longitud()}


@router.post("/expedientes", status_code=status.HTTP_201_CREATED, summary="Ingresa un expediente con sus PDF")
async def crear(
    usuario: OperadorDep,
    expedientes: ExpedientesDep,
    archivos: Annotated[list[UploadFile], File(description="Documentos PDF del cliente")],
    proceso: Annotated[str, Form()],
    canal: Annotated[str, Form(max_length=40)] = "Web",
    region: Annotated[str, Form(max_length=40)] = "Lima",
    cliente: Annotated[str | None, Form(max_length=120)] = None,
    dni: Annotated[str | None, Form(max_length=8)] = None,
    monto: Annotated[float | None, Form(gt=0)] = None,
    plazo_meses: Annotated[int | None, Form(ge=1, le=120)] = None,
    credito: Annotated[str | None, Form(max_length=40)] = None,
    saldo_credito: Annotated[float | None, Form(gt=0)] = None,
    plazo_restante_meses: Annotated[int | None, Form(ge=1, le=360)] = None,
    tarjeta: Annotated[str | None, Form(pattern=r"^\d{4}$")] = None,
) -> Json:
    # Se lee un byte más que el máximo: basta para rechazar un archivo grande sin cargarlo completo.
    limite = expedientes.settings.max_mb_por_documento * 1024 * 1024 + 1
    datos = {
        "monto": monto,
        "plazo_meses": plazo_meses,
        "credito": credito,
        "saldo_credito": saldo_credito,
        "plazo_restante_meses": plazo_restante_meses,
        "tarjeta": tarjeta,
    }
    nuevo = NuevoExpediente(
        proceso=proceso,
        archivos=[Archivo((a.filename or "documento.pdf")[-120:], await a.read(limite)) for a in archivos],
        canal=canal,
        region=region,
        cliente=(cliente or "").strip() or None,
        dni=dni or None,
        solicitud={k: v for k, v in datos.items() if v is not None},
    )
    try:
        numero = await expedientes.crear(nuevo, usuario)
    except SolicitudInvalida as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return {"id": numero}


@router.get("/expedientes/{expediente_id}", summary="Detalle de un expediente")
async def detalle(expediente_id: str, usuario: UsuarioDep, expedientes: ExpedientesDep) -> Json:
    try:
        return presentar_detalle(await expedientes.detalle(expediente_id), usuario)
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/expedientes/{expediente_id}/revelar", summary="Muestra un dato enmascarado")
async def revelar(expediente_id: str, campo: str, usuario: OperadorDep, expedientes: ExpedientesDep, documento_id: str | None = None) -> Json:
    """El acceso queda registrado en la auditoría del expediente."""
    try:
        return {"valor": await expedientes.revelar(expediente_id, campo, documento_id, usuario)}
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/expedientes/{expediente_id}/eventos", summary="Línea de tiempo en vivo (Server-Sent Events)")
async def eventos(expediente_id: str, request: Request, usuario: UsuarioDep, expedientes: ExpedientesDep, desde: int = 0) -> StreamingResponse:
    """Emite ``evento`` por cada evento nuevo, ``estado`` cuando cambia el expediente y ``fin`` al terminar el pipeline."""
    if not await expedientes.repo.existe(expediente_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expediente no encontrado")

    async def generar() -> AsyncIterator[str]:
        ultimo_id, estado_anterior = desde, None
        inicio = ultima_novedad = time.monotonic()
        while time.monotonic() - inicio < DURACION_MAXIMA_SSE_S and not await request.is_disconnected():
            nuevos = await expedientes.repo.eventos_desde(expediente_id, ultimo_id)
            for evento in nuevos:
                ultimo_id = evento["id"]
                yield _sse("evento", evento)
            expediente = await expedientes.repo.expediente(expediente_id)
            if expediente is None:
                return
            estado = {k: expediente[k] for k in ("estado", "etapa_actual", "resultado", "intentos")}
            if estado != estado_anterior:
                estado_anterior = estado
                yield _sse("estado", estado)
            if nuevos:
                ultima_novedad = time.monotonic()
            elif estado["estado"] not in EN_PIPELINE and time.monotonic() - ultima_novedad > ESPERA_FINAL_S:
                yield _sse("fin", {})
                return
            else:
                yield ": activo\n\n"
            await asyncio.sleep(INTERVALO_SSE_S)

    return StreamingResponse(generar(), media_type="text/event-stream", headers=CABECERAS_SSE)


def _sse(evento: str, datos: dict[str, Any]) -> str:
    return f"event: {evento}\ndata: {json.dumps(jsonable_encoder(datos), ensure_ascii=False)}\n\n"


# ------------------------------------------------------------------ decisión
class DecisionFinal(BaseModel):
    accion: Literal[
        "enviar_evaluacion",
        "registrar_endoso",
        "observar_y_notificar",
        "derivar_especialista",
        "aprobar_revision",
        "confirmar_derivacion",
        "reasignar",
    ]
    nota: str | None = Field(default=None, max_length=1000)
    segundos_revision: float = Field(default=0, ge=0, le=36_000)


@router.post("/expedientes/{expediente_id}/decision", summary="Registra la decisión final y cierra el expediente")
async def decidir(expediente_id: str, datos: DecisionFinal, usuario: OperadorDep, expedientes: ExpedientesDep) -> Json:
    try:
        await expedientes.decidir(expediente_id, datos.accion, datos.nota, datos.segundos_revision, usuario)
        return presentar_detalle(await expedientes.detalle(expediente_id), usuario)
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except OperacionInvalida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/expedientes/{expediente_id}/reintentar", status_code=status.HTTP_202_ACCEPTED, summary="Vuelve a encolar un expediente en error")
async def reintentar(expediente_id: str, usuario: OperadorDep, expedientes: ExpedientesDep) -> Json:
    try:
        await expedientes.reintentar(expediente_id, usuario)
    except NoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except OperacionInvalida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"id": expediente_id}


@router.post("/expedientes/{expediente_id}/reabrir", summary="Reabre un expediente cerrado")
async def reabrir(expediente_id: str, usuario: SupervisorDep, expedientes: ExpedientesDep) -> Json:
    try:
        await expedientes.reabrir(expediente_id, usuario)
    except OperacionInvalida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"id": expediente_id}
