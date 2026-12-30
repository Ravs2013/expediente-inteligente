"""Dependencias de FastAPI: usuario autenticado, permisos y servicios de la aplicación."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..acceso.modelos import Rol, Usuario
from ..acceso.repositorio import Cuenta
from ..acceso.servicio import ServicioAcceso
from ..acceso.sesiones import SesionInvalida
from ..asistente.servicio import ServicioChat
from ..config import Settings
from ..db.conexion import Pool
from ..expedientes.servicio import ServicioExpedientes
from ..observabilidad import request_id_actual


@dataclass(frozen=True)
class Servicios:
    """Servicios creados al arrancar la API."""

    settings: Settings
    pool: Pool
    acceso: ServicioAcceso
    expedientes: ServicioExpedientes
    chat: ServicioChat | None  # None: ningún modelo de chat tiene clave configurada


def obtener_servicios(request: Request) -> Servicios:
    servicios: Servicios = request.app.state.servicios
    return servicios


ServiciosDep = Annotated[Servicios, Depends(obtener_servicios)]
_bearer = HTTPBearer(auto_error=False, description="Token que devuelve POST /v1/sesion")


async def obtener_cuenta(servicios: ServiciosDep, credencial: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Cuenta:
    """Cuenta de la sesión, aunque tenga pendiente el cambio de su contraseña temporal."""
    if credencial is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Inicia sesión para continuar")
    try:
        return await servicios.acceso.cuenta_de_token(credencial.credentials)
    except SesionInvalida as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


CuentaDep = Annotated[Cuenta, Depends(obtener_cuenta)]


async def obtener_usuario(cuenta: CuentaDep) -> Usuario:
    if cuenta.clave_temporal:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cambia tu contraseña temporal para continuar")
    return cuenta.como_usuario(request_id_actual.get())


UsuarioDep = Annotated[Usuario, Depends(obtener_usuario)]


async def requerir_operador(usuario: UsuarioDep) -> Usuario:
    if not usuario.puede_operar:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu rol es de solo lectura")
    return usuario


async def requerir_supervisor(usuario: UsuarioDep) -> Usuario:
    if usuario.rol is not Rol.SUPERVISOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo disponible para supervisores")
    return usuario


OperadorDep = Annotated[Usuario, Depends(requerir_operador)]
SupervisorDep = Annotated[Usuario, Depends(requerir_supervisor)]


def obtener_expedientes(servicios: ServiciosDep) -> ServicioExpedientes:
    return servicios.expedientes


def obtener_chat(servicios: ServiciosDep) -> ServicioChat:
    if servicios.chat is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "El asistente no está disponible: ningún modelo tiene clave configurada")
    return servicios.chat


ExpedientesDep = Annotated[ServicioExpedientes, Depends(obtener_expedientes)]
ChatDep = Annotated[ServicioChat, Depends(obtener_chat)]

type Json = dict[str, Any]
