"""Lectura de las vistas ``mcp`` de PostgreSQL.

El rol de base de datos del gateway solo tiene ``SELECT`` sobre ese esquema y las sesiones son de solo lectura: aunque una
consulta se construyera mal, no podría escribir ni alcanzar las tablas con datos personales.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from azure.identity.aio import DefaultAzureCredential
from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import Settings

ALCANCE_POSTGRES = "https://ossrdbms-aad.database.windows.net/.default"
VIDA_MAXIMA_CONEXION_S = 45 * 60  # los tokens de Entra ID duran cerca de una hora

type Fila = dict[str, Any]
type Pool = AsyncConnectionPool[AsyncConnection[Fila]]


@lru_cache
def _credencial(client_id: str | None) -> DefaultAzureCredential:
    return DefaultAzureCredential(managed_identity_client_id=client_id)


class ConexionEntra(AsyncConnection[Any]):
    """Conexión que usa como contraseña un token vigente de Microsoft Entra ID."""

    @classmethod
    async def connect(cls, conninfo: str = "", *, client_id: str | None = None, **kwargs: Any) -> ConexionEntra:  # type: ignore[override]
        token = await _credencial(client_id).get_token(ALCANCE_POSTGRES)
        conexion: ConexionEntra = await super().connect(conninfo, **{**kwargs, "password": token.token})
        return conexion


def crear_pool(settings: Settings) -> Pool:
    """Pool sin abrir. Se abre sin esperar: en un despliegue nuevo, la API puede no haber creado aún el rol del gateway."""
    conninfo = make_conninfo(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        sslmode=settings.postgres_sslmode,
        options=f"-c statement_timeout={settings.consulta_timeout_ms} -c default_transaction_read_only=on",
    )
    argumentos: dict[str, Any] = {"autocommit": True, "row_factory": dict_row}
    clase: type[AsyncConnection[Any]] = AsyncConnection
    if settings.postgres_password is not None:
        argumentos["password"] = settings.postgres_password.get_secret_value()
    else:
        clase = ConexionEntra
        argumentos["client_id"] = settings.azure_client_id
    return AsyncConnectionPool(conninfo, connection_class=clase, kwargs=argumentos, min_size=1, max_size=6, max_lifetime=VIDA_MAXIMA_CONEXION_S, open=False)


class Lector:
    """Ejecuta consultas con parámetros."""

    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    async def filas(self, consulta: str, parametros: Sequence[Any] = ()) -> list[Fila]:
        async with self._pool.connection() as conn:
            return await (await conn.execute(consulta, tuple(parametros))).fetchall()

    async def fila(self, consulta: str, parametros: Sequence[Any] = ()) -> Fila | None:
        async with self._pool.connection() as conn:
            return await (await conn.execute(consulta, tuple(parametros))).fetchone()
