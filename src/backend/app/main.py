"""API HTTP: sesión, expedientes, asistente IA e indicadores. También sirve la web app.

Ejecución local, con los servicios de ``compose.yaml``: ``uvicorn --factory app.main:app --reload``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from azure.core.exceptions import AzureError
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from . import __version__
from .acceso.repositorio import RepositorioCuentas
from .acceso.servicio import ServicioAcceso, asegurar_supervisor_inicial
from .api import router
from .api.dependencias import Servicios
from .asistente.dependencias import crear_dependencias
from .asistente.repositorio import ConversacionesPostgres
from .asistente.servicio import ServicioChat
from .config import Settings, get_settings
from .db.conexion import Pool, abrir_pool
from .db.migrador import migrar
from .db.roles import aplicar_roles
from .expedientes.servicio import abrir_expedientes
from .modelos.registro import RegistroLlamadas
from .modelos.resiliencia import Politica, configurar
from .observabilidad import configurar_observabilidad, crear_trazador_langchain, request_id_actual

log = logging.getLogger("expediente.api")

CSP = "; ".join(
    (
        "default-src 'self'",
        "img-src 'self' data: blob:",
        "frame-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)
CABECERAS_DE_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


async def _crear_chat(settings: Settings, pool: Pool) -> ServicioChat | None:
    """Asistente IA, o ``None`` si ningún modelo de chat tiene clave: el pipeline funciona sin él."""
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()
    try:
        deps = await crear_dependencias(settings)
    except ValueError as exc:
        log.warning("Asistente IA desactivado: %s", exc)
        return None
    trazador = crear_trazador_langchain(settings.applicationinsights_connection_string, contenido=settings.trazar_contenido)
    return ServicioChat(deps, ConversacionesPostgres(pool), checkpointer, sal=settings.secreto("sal_seudonimos"), trazador=trazador)


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    """Aplica las migraciones pendientes y crea los servicios."""
    settings: Settings = app.state.settings
    configurar(Politica.desde_settings(settings))
    async with await abrir_pool(settings) as pool:
        await migrar(pool)
        await aplicar_roles(settings, pool)
        cuentas = RepositorioCuentas(pool)
        await asegurar_supervisor_inicial(cuentas, settings)
        async with RegistroLlamadas(pool, "api").activo(), abrir_expedientes(settings, pool) as expedientes:
            await expedientes.repo.sincronizar_catalogos()
            chat = await _crear_chat(settings, pool)
            app.state.servicios = Servicios(settings, pool, ServicioAcceso.desde_settings(cuentas, settings), expedientes, chat)
            log.info("API lista", extra={"entorno": settings.entorno, "version": __version__, "asistente": chat is not None})
            yield
            if chat is not None:
                await chat.cerrar()


async def _asegurar_respuesta(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Propaga el id de la solicitud, oculta los errores no controlados y agrega las cabeceras de seguridad."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request_id_actual.set(request_id)
    try:
        respuesta = await call_next(request)
    except Exception:
        log.exception("Error no controlado", extra={"ruta": request.url.path})
        respuesta = JSONResponse({"detail": "Error interno"}, status_code=500)
    respuesta.headers.update(CABECERAS_DE_SEGURIDAD)
    # Los datos no se guardan en el navegador; la web app se revalida con su ETag en cada carga.
    respuesta.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/v1/") else "no-cache")
    respuesta.headers["X-Request-Id"] = request_id
    if not request.url.path.startswith("/docs"):
        respuesta.headers["Content-Security-Policy"] = CSP
    if request.url.scheme == "https":
        respuesta.headers["Strict-Transport-Security"] = "max-age=31536000"
    return respuesta


async def _almacenamiento_no_disponible(request: Request, exc: Exception) -> JSONResponse:
    log.error("Azure Storage no responde", extra={"ruta": request.url.path, "error": type(exc).__name__})
    return JSONResponse({"detail": "El almacenamiento no responde. Vuelve a intentarlo en unos minutos."}, status_code=503)


def crear_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Expediente Inteligente",
        version=__version__,
        lifespan=ciclo_de_vida,
        docs_url=None if settings.es_produccion else "/docs",
        openapi_url=None if settings.es_produccion else "/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.middleware("http")(_asegurar_respuesta)
    app.add_exception_handler(AzureError, _almacenamiento_no_disponible)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
        )
    app.include_router(router)
    if settings.web_dir.is_dir():
        _servir_web(app, settings)
    return app


def _servir_web(app: FastAPI, settings: Settings) -> None:
    app.mount("/web", StaticFiles(directory=settings.web_dir), name="web")

    @app.get("/", include_in_schema=False)
    async def inicio() -> FileResponse:
        return FileResponse(settings.web_dir / "index.html")


def app() -> FastAPI:
    """Fábrica para uvicorn: ``uvicorn --factory app.main:app``."""
    settings = get_settings()
    configurar_observabilidad(settings.log_level, settings.applicationinsights_connection_string, "expediente-api")
    return crear_app(settings)
