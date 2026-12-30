"""Administración de cuentas, solo para supervisores."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from ..acceso.modelos import Rol
from ..acceso.repositorio import CuentaDuplicada
from ..acceso.servicio import CuentaNoEncontrada, ErrorAcceso
from .dependencias import Json, ServiciosDep, SupervisorDep

router = APIRouter(prefix="/v1/cuentas", tags=["Cuentas"])


class DatosDeCuenta(BaseModel):
    nombre: str = Field(min_length=2, max_length=80)
    rol: Rol
    equipo: str | None = Field(default=None, max_length=60)


class NuevaCuenta(DatosDeCuenta):
    usuario: str = Field(min_length=3, max_length=40)


class CambioDeCuenta(DatosDeCuenta):
    activo: bool


@router.get("", summary="Cuentas de la plataforma")
async def listar(supervisor: SupervisorDep, servicios: ServiciosDep) -> Json:
    return {"cuentas": [c.resumen() for c in await servicios.acceso.listar()]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crea una cuenta")
async def crear(datos: NuevaCuenta, supervisor: SupervisorDep, servicios: ServiciosDep) -> Json:
    """La contraseña temporal se muestra una sola vez; el usuario la cambia al entrar."""
    try:
        cuenta, clave = await servicios.acceso.crear(datos.usuario, datos.nombre, datos.rol, datos.equipo, creado_por=supervisor.id)
    except CuentaDuplicada as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ErrorAcceso as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return {"cuenta": cuenta.resumen(), "clave_temporal": clave}


@router.put("/{usuario}", summary="Actualiza una cuenta o la desactiva")
async def actualizar(usuario: str, datos: CambioDeCuenta, supervisor: SupervisorDep, servicios: ServiciosDep) -> Json:
    try:
        cuenta = await servicios.acceso.actualizar(usuario, nombre=datos.nombre, rol=datos.rol, equipo=datos.equipo, activo=datos.activo, autor=supervisor)
    except CuentaNoEncontrada as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ErrorAcceso as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return {"cuenta": cuenta.resumen()}


@router.post("/{usuario}/clave", summary="Restablece la contraseña de una cuenta")
async def restablecer(usuario: str, supervisor: SupervisorDep, servicios: ServiciosDep) -> Json:
    try:
        cuenta, clave = await servicios.acceso.restablecer_clave(usuario)
    except CuentaNoEncontrada as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return {"cuenta": cuenta.resumen(), "clave_temporal": clave}
