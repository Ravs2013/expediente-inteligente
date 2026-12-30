"""Conexiones a PostgreSQL con Microsoft Entra ID.

En Azure no hay contraseña de base de datos: la identidad administrada pide un token y lo usa como contraseña. Los tokens
duran cerca de una hora, por lo que el pool renueva cada conexión antes de ese plazo. En desarrollo se usa
``POSTGRES_PASSWORD``.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from azure.identity.aio import DefaultAzureCredential
from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from ..config import Settings

log = logging.getLogger("expediente.db")

ALCANCE_POSTGRES = "https://ossrdbms-aad.database.windows.net/.default"
VIDA_MAXIMA_CONEXION_S = 45 * 60

type Conexion = AsyncConnection[dict[str, Any]]
type Pool = AsyncConnectionPool[Conexion]


@lru_cache
def credencial_azure(client_id: str | None) -> DefaultAzureCredential:
    """Credencial compartida del proceso (identidad administrada en Azure, sesión de ``az login`` en local)."""
    return DefaultAzureCredential(managed_identity_client_id=client_id)


class ConexionEntra(AsyncConnection[Any]):
    """Conexión que usa como contraseña un token vigente de Microsoft Entra ID."""

    @classmethod
    async def connect(cls, conninfo: str = "", *, client_id: str | None = None, **kwargs: Any) -> ConexionEntra:  # type: ignore[override]
        token = await credencial_azure(client_id).get_token(ALCANCE_POSTGRES)
        conexion: ConexionEntra = await super().connect(conninfo, **{**kwargs, "password": token.token})
        return conexion


def _parametros(settings: Settings, base: str | None = None) -> tuple[str, type[AsyncConnection[Any]], dict[str, Any]]:
    """Cadena de conexión, clase de conexión y argumentos según el modo de autenticación."""
    conninfo = make_conninfo(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=base or settings.postgres_db,
        user=settings.postgres_user,
        sslmode=settings.postgres_sslmode,
    )
    argumentos: dict[str, Any] = {"autocommit": True, "row_factory": dict_row}
    if settings.postgres_password is not None:
        return conninfo, AsyncConnection, {**argumentos, "password": settings.postgres_password.get_secret_value()}
    return conninfo, ConexionEntra, {**argumentos, "client_id": settings.azure_client_id}


async def conectar(settings: Settings, base: str | None = None) -> Conexion:
    """Conexión individual con autocommit, fuera del pool."""
    conninfo, clase, argumentos = _parametros(settings, base)
    return await clase.connect(conninfo, **argumentos)


async def abrir_pool(settings: Settings, *, maximo: int = 10) -> Pool:
    """Abre el pool de conexiones y espera la primera."""
    conninfo, clase, argumentos = _parametros(settings)
    # El checkpointer de LangGraph exige prepare_threshold=0.
    pool: Pool = AsyncConnectionPool(
        conninfo,
        connection_class=clase,
        kwargs={**argumentos, "prepare_threshold": 0},
        min_size=1,
        max_size=maximo,
        max_lifetime=VIDA_MAXIMA_CONEXION_S,
        open=False,
    )
    await pool.open(wait=True, timeout=30)
    log.info("Pool de PostgreSQL abierto", extra={"entra_id": clase is ConexionEntra})
    return pool
