"""Endpoints HTTP de la plataforma, agrupados por recurso."""

from fastapi import APIRouter

from . import asistente, cuentas, documentos, expedientes, plataforma, salud, sesion

router = APIRouter()
for modulo in (salud, sesion, cuentas, expedientes, documentos, asistente, plataforma):
    router.include_router(modulo.router)

__all__ = ["router"]
