"""Inicio de sesión, usuario actual y cambio de contraseña."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, SecretStr

from ..acceso.repositorio import Cuenta
from ..acceso.servicio import AccesoBloqueado, CredencialesInvalidas, ErrorAcceso, SesionIniciada
from ..observabilidad import request_id_actual
from .dependencias import CuentaDep, Json, ServiciosDep

router = APIRouter(prefix="/v1/sesion", tags=["Sesión"])


class Credenciales(BaseModel):
    usuario: str = Field(min_length=1, max_length=60)
    clave: SecretStr = Field(max_length=200)


class CambioDeClave(BaseModel):
    actual: SecretStr = Field(max_length=200)
    nueva: SecretStr = Field(max_length=200)


def _datos_de_cuenta(cuenta: Cuenta) -> Json:
    return {**cuenta.como_usuario(request_id_actual.get()).como_dict(), "clave_temporal": cuenta.clave_temporal}


def _ip_del_cliente(request: Request) -> str:
    """Última dirección de ``X-Forwarded-For``: la agrega el ingreso, mientras que las anteriores las declara el cliente."""
    reenviada = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
    return reenviada or (request.client.host if request.client else "desconocida")


def _respuesta(sesion: SesionIniciada) -> Json:
    return {"token": sesion.token, "vence": sesion.vence.isoformat(), "usuario": _datos_de_cuenta(sesion.cuenta)}


@router.post("", summary="Inicia sesión")
async def iniciar(datos: Credenciales, request: Request, servicios: ServiciosDep) -> Json:
    """Devuelve un token de sesión. Tras varios intentos fallidos, la cuenta se bloquea por unos minutos."""
    try:
        sesion = await servicios.acceso.iniciar_sesion(datos.usuario, datos.clave.get_secret_value(), _ip_del_cliente(request))
    except AccesoBloqueado as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except CredencialesInvalidas as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return _respuesta(sesion)


@router.get("", summary="Usuario de la sesión")
async def actual(cuenta: CuentaDep) -> Json:
    return _datos_de_cuenta(cuenta)


@router.post("/clave", summary="Cambia la contraseña propia")
async def cambiar_clave(datos: CambioDeClave, cuenta: CuentaDep, servicios: ServiciosDep) -> Json:
    """Invalida las sesiones anteriores y devuelve una nueva."""
    try:
        sesion = await servicios.acceso.cambiar_clave(cuenta.usuario, datos.actual.get_secret_value(), datos.nueva.get_secret_value())
    except ErrorAcceso as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _respuesta(sesion)
