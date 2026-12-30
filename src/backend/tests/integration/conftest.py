"""Infraestructura de las pruebas de integración: PostgreSQL y Azurite reales, y dobles HTTP de los proveedores de IA.

Cada prueba usa su propia base de datos, contenedor y cola. La conexión se toma de las variables estándar de libpq
(``PGHOST``, ``PGPORT``, ``PGUSER``, ``PGPASSWORD``) y, por defecto, de los servicios de ``compose.yaml``. Si no están
disponibles, las pruebas se omiten; en integración continua (variable ``CI``) eso es un error.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import closing

import httpx
import psycopg
import pytest
from app.acceso.modelos import Rol
from app.acceso.repositorio import RepositorioCuentas
from app.acceso.servicio import ServicioAcceso
from app.config import Settings
from app.db.conexion import Pool, abrir_pool
from app.db.migrador import migrar
from app.expedientes.extraccion import MotorExtraccion
from app.expedientes.pipeline import Pipeline
from app.expedientes.recepcion import Recepcion
from app.expedientes.repositorio import RepositorioExpedientes
from app.expedientes.servicio import ServicioExpedientes, abrir_almacenamiento
from app.main import crear_app
from app.modelos.registro import RegistroLlamadas
from app.modelos.resiliencia import Politica, configurar
from app.prompting import catalogo_de
from fastapi import FastAPI

from tests.dobles import crear_settings

from .proveedores import LectorDePruebas

SERVIDOR = {
    "postgres_host": os.getenv("PGHOST", "localhost"),
    "postgres_port": int(os.getenv("PGPORT", "5432")),
    "postgres_user": os.getenv("PGUSER", "postgres"),
    "postgres_password": os.getenv("PGPASSWORD", "postgres"),
    "postgres_sslmode": "disable",
}
ALMACENAMIENTO = os.getenv(
    "AZURE_STORAGE_CONNECTION_STRING",
    "AccountName=local;AccountKey=bG9jYWw=;BlobEndpoint=http://127.0.0.1:10000/local;QueueEndpoint=http://127.0.0.1:10001/local",
)


def _conectar(base: str = "postgres") -> psycopg.Connection:
    return psycopg.connect(
        host=SERVIDOR["postgres_host"],
        port=SERVIDOR["postgres_port"],
        user=SERVIDOR["postgres_user"],
        password=SERVIDOR["postgres_password"],
        dbname=base,
        autocommit=True,
        connect_timeout=3,
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integracion)


@pytest.fixture(scope="session")
def servidor() -> None:
    """Comprueba que PostgreSQL y Azurite respondan."""
    try:
        _conectar().close()
        httpx.get("http://127.0.0.1:10000/local", timeout=3)
    except (psycopg.OperationalError, httpx.HTTPError) as exc:
        if os.getenv("CI"):
            raise
        pytest.skip(f"Faltan PostgreSQL o Azurite (docker compose up -d postgres azurite): {type(exc).__name__}")


@pytest.fixture
def settings(servidor: None) -> Iterator[Settings]:
    nombre = f"prueba_{uuid.uuid4().hex[:12]}"
    with closing(_conectar()) as conn:
        conn.execute(f'CREATE DATABASE "{nombre}"')
    recurso = nombre.replace("_", "-")
    yield crear_settings(
        **SERVIDOR,
        postgres_db=nombre,
        azure_storage_connection_string=ALMACENAMIENTO,
        contenedor_expedientes=recurso,
        cola_expedientes=recurso,
        supervisor_inicial_clave="clave temporal inicial",
        procesador_espera_vacia_s=0.05,
        mcp_gateway_url="http://127.0.0.1:1/mcp",  # sin gateway: las pruebas del asistente usan herramientas propias
    )
    with closing(_conectar()) as conn:
        conn.execute(f'DROP DATABASE "{nombre}" WITH (FORCE)')


@pytest.fixture
async def pool(settings: Settings) -> AsyncIterator[Pool]:
    async with await abrir_pool(settings) as pool:
        await migrar(pool)
        yield pool


@pytest.fixture
def lector() -> Iterator[LectorDePruebas]:
    """Proveedores de IA, y política sin esperas entre intentos."""
    configurar(Politica(espera_inicial_s=0, espera_maxima_s=0.01))
    yield LectorDePruebas()
    configurar(Politica())


@pytest.fixture
async def servicio(settings: Settings, pool: Pool, lector: LectorDePruebas) -> AsyncIterator[ServicioExpedientes]:
    """Servicio de expedientes con almacenamiento real y los dobles de los proveedores; las llamadas a modelos se registran."""
    repo = RepositorioExpedientes(pool)
    await repo.sincronizar_catalogos()
    motor = MotorExtraccion(settings, catalogo_de(settings), httpx.AsyncClient(transport=httpx.MockTransport(lector)))
    async with abrir_almacenamiento(settings) as (almacen, cola), RegistroLlamadas(pool, "pruebas").activo():
        yield ServicioExpedientes(settings, repo, almacen, cola, motor, Pipeline(repo, almacen, motor), Recepcion(repo, almacen, cola, settings))


# ------------------------------------------------------------------ API
@pytest.fixture
async def aplicacion(settings: Settings) -> AsyncIterator[FastAPI]:
    """API completa. Sin claves de modelos: el asistente se agrega en las pruebas que lo usan."""
    sin_claves = settings.model_copy(update={"gemini_api_key": None, "groq_api_key": None})
    app = crear_app(sin_claves)
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def anonimo(aplicacion: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(aplicacion), base_url="http://prueba") as cliente:
        yield cliente


async def _cliente_de(aplicacion: FastAPI, usuario: str, nombre: str, rol: Rol) -> httpx.AsyncClient:
    """Cliente HTTP con la sesión iniciada de una cuenta nueva."""
    acceso = ServicioAcceso.desde_settings(RepositorioCuentas(aplicacion.state.servicios.pool), aplicacion.state.settings)
    _, temporal = await acceso.crear(usuario, nombre, rol, None, creado_por="pruebas")
    sesion = await acceso.cambiar_clave(usuario, temporal, "una frase larga y segura")
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(aplicacion), base_url="http://prueba", headers={"Authorization": f"Bearer {sesion.token}"}, timeout=30
    )


@pytest.fixture
async def analista(aplicacion: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with await _cliente_de(aplicacion, "ana", "Ana Analista", Rol.ANALISTA) as cliente:
        yield cliente


@pytest.fixture
async def supervisor(aplicacion: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with await _cliente_de(aplicacion, "sofia", "Sofía Supervisora", Rol.SUPERVISOR) as cliente:
        yield cliente


@pytest.fixture
async def auditor(aplicacion: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with await _cliente_de(aplicacion, "aldo", "Aldo Auditor", Rol.AUDITOR) as cliente:
        yield cliente
