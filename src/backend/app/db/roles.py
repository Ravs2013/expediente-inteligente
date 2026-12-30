"""Roles de PostgreSQL de las demás identidades, con los permisos mínimos.

En Azure Database for PostgreSQL, el rol de una identidad de Microsoft Entra se crea con
``pgaadauth_create_principal_with_oid`` desde la base ``postgres``, y lo hace un administrador del servidor: la identidad de
la API. Después, en la base de la aplicación, cada rol recibe solo lo que necesita:

- procesador: lee y escribe el pipeline (``exp``) y registra llamadas a modelos (``obs``);
- gateway MCP: lee las vistas minimizadas (``mcp``);
- lectores de Power BI: leen las vistas de análisis (``bi``).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import sql

from ..config import Settings
from .conexion import Conexion, Pool, conectar

log = logging.getLogger("expediente.db.roles")

_PERMISOS_PROCESADOR = (
    "GRANT USAGE ON SCHEMA exp, obs TO {rol}",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA exp TO {rol}",
    "GRANT SELECT, INSERT ON obs.llamadas_modelo TO {rol}",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA exp, obs TO {rol}",
)
_PERMISOS_GATEWAY = ("GRANT USAGE ON SCHEMA mcp TO {rol}", "GRANT SELECT ON ALL TABLES IN SCHEMA mcp TO {rol}")
_PERMISOS_LECTOR_BI = ("GRANT USAGE ON SCHEMA bi TO {rol}", "GRANT SELECT ON ALL TABLES IN SCHEMA bi TO {rol}")


@dataclass(frozen=True)
class Principal:
    """Identidad de Microsoft Entra: el nombre es el del rol con el que se conecta a PostgreSQL."""

    nombre: str
    object_id: str
    tipo: str  # service | user

    @classmethod
    def leer(cls, texto: str | None, tipo: str) -> list[Principal]:
        """``"nombre|object-id,nombre2|object-id2"`` como lista; los elementos incompletos se ignoran."""
        principales = []
        for item in (texto or "").split(","):
            nombre, _, object_id = (parte.strip() for parte in item.partition("|"))
            if nombre:
                principales.append(cls(nombre, object_id, tipo))
        return principales


async def aplicar_roles(settings: Settings, pool: Pool) -> None:
    """Crea los roles que falten y aplica sus permisos. Un fallo en un rol no impide que la API arranque."""
    asignaciones: list[tuple[list[Principal], Sequence[str]]] = [
        (Principal.leer(settings.pg_rol_procesador, "service"), _PERMISOS_PROCESADOR),
        (Principal.leer(settings.pg_rol_gateway, "service"), _PERMISOS_GATEWAY),
        (Principal.leer(settings.pg_lectores_bi, "user"), _PERMISOS_LECTOR_BI),
    ]
    for principales, permisos in asignaciones:
        for principal in principales:
            try:
                await _aplicar(settings, pool, principal, permisos)
            except Exception:
                log.exception("No se pudieron aplicar los permisos", extra={"rol": principal.nombre})


async def _aplicar(settings: Settings, pool: Pool, principal: Principal, permisos: Sequence[str]) -> None:
    async with pool.connection() as conn:
        existe = await _existe(conn, principal.nombre)
    if not existe and principal.object_id:
        async with await conectar(settings, "postgres") as admin:
            await admin.execute(
                "SELECT * FROM pgaadauth_create_principal_with_oid(%s, %s, %s, false, false)", (principal.nombre, principal.object_id, principal.tipo)
            )
        log.info("Rol de Microsoft Entra creado", extra={"rol": principal.nombre})
    elif not existe:
        log.warning("El rol no existe y no se indicó su object-id: se omiten sus permisos", extra={"rol": principal.nombre})
        return
    rol = sql.Identifier(principal.nombre)
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {base} TO {rol}").format(base=sql.Identifier(settings.postgres_db), rol=rol))
        for permiso in permisos:
            await conn.execute(sql.SQL(permiso).format(rol=rol))


async def _existe(conn: Conexion, rol: str) -> bool:
    return await (await conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (rol,))).fetchone() is not None
