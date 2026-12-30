"""Gateway completo sobre ASGI: cada llamada pasa por la autenticación, las cabeceras de identidad y el protocolo MCP."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Any

import httpx2
import psycopg
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from gateway.config import Settings
from gateway.main import crear_app
from starlette.applications import Starlette

CLAVE = "clave-vigente"
MIGRACIONES = Path(__file__).resolve().parents[2] / "backend" / "app" / "db" / "sql"
SERVIDOR = {
    "host": os.getenv("PGHOST", "localhost"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
}

type Llamar = Callable[..., Any]


def crear_settings(**valores: Any) -> Settings:
    base = {"gateway_api_keys": f"clave-anterior, {CLAVE}", "sal_seudonimos": "sal", "postgres_password": "x", "postgres_sslmode": "disable"}
    return Settings(_env_file=None, **{**base, **valores})


def _conectar(base: str) -> psycopg.Connection:
    return psycopg.connect(**SERVIDOR, dbname=base, autocommit=True, connect_timeout=3)


@pytest.fixture
def base_de_datos() -> Iterator[Settings]:
    """Base nueva con las migraciones de la API y dos expedientes."""
    nombre = f"gateway_{uuid.uuid4().hex[:12]}"
    try:
        with closing(_conectar("postgres")) as conn:
            conn.execute(f'CREATE DATABASE "{nombre}"')
    except psycopg.OperationalError as exc:
        if os.getenv("CI"):
            raise
        pytest.skip(f"Falta PostgreSQL (docker compose up -d postgres): {type(exc).__name__}")
    with closing(_conectar(nombre)) as conn:
        for archivo in ("V1__esquema_inicial.sql", "R__vistas_de_lectura.sql"):
            conn.execute((MIGRACIONES / archivo).read_text(encoding="utf-8"))
        conn.execute((Path(__file__).parent / "datos.sql").read_text(encoding="utf-8"))
    yield crear_settings(
        postgres_host=SERVIDOR["host"],
        postgres_port=SERVIDOR["port"],
        postgres_user=SERVIDOR["user"],
        postgres_password=SERVIDOR["password"],
        postgres_db=nombre,
    )
    with closing(_conectar("postgres")) as conn:
        conn.execute(f'DROP DATABASE "{nombre}" WITH (FORCE)')


@pytest.fixture
def settings() -> Settings:
    """Sin base de datos: para lo que se resuelve antes de consultar."""
    return crear_settings(postgres_port=1)


@asynccontextmanager
async def en_servicio(app: Starlette) -> AsyncIterator[None]:
    """Ciclo de vida de la aplicación en una tarea propia: anyio exige abrirlo y cerrarlo desde la misma tarea."""
    iniciado, detener = asyncio.Event(), asyncio.Event()

    async def vivir() -> None:
        async with app.router.lifespan_context(app):
            iniciado.set()
            await detener.wait()

    async with asyncio.TaskGroup() as tareas:
        tareas.create_task(vivir())
        await iniciado.wait()
        try:
            yield
        finally:
            detener.set()


@pytest.fixture
async def http(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    app = crear_app(settings)
    async with en_servicio(app), httpx2.AsyncClient(transport=httpx2.ASGITransport(app), base_url="http://gateway") as cliente:
        yield cliente


@pytest.fixture
async def llamar(settings: Settings) -> AsyncIterator[Llamar]:
    """``await llamar("herramienta", rol="analista", **argumentos)`` devuelve el JSON de la respuesta o del error."""
    app = crear_app(settings)

    def crear_cliente(**opciones: Any) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(**{**opciones, "transport": httpx2.ASGITransport(app)})

    async def _llamar(herramienta: str, *, rol: str | None = "analista", **argumentos: Any) -> dict[str, Any]:
        cabeceras = {"Authorization": f"Bearer {CLAVE}", "X-User-Id": "ana", "X-Request-Id": "solicitud-1", **({"X-User-Role": rol} if rol else {})}
        transporte = StreamableHttpTransport("http://gateway/mcp", headers=cabeceras, httpx_client_factory=crear_cliente)
        async with Client(transporte) as cliente:
            resultado = await cliente.call_tool(herramienta, argumentos, raise_on_error=False)
        texto = resultado.content[0].text
        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            return {"error": {"tipo": "validacion", "mensaje": texto}}

    async with en_servicio(app):
        yield _llamar
