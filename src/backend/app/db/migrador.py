"""Migraciones de PostgreSQL con la convención de Flyway.

- ``V<n>__<descripción>.sql``: se aplica una sola vez, en orden. Un archivo aplicado no se edita: el migrador compara su
  huella y se detiene si cambió.
- ``R__<descripción>.sql``: definiciones repetibles (vistas). Se vuelven a aplicar cuando cambia su contenido, después de
  las versionadas.

El historial queda en ``migraciones.historial``. Un bloqueo consultivo de transacción permite que varias réplicas arranquen
a la vez: una aplica los cambios y las demás esperan.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .conexion import Conexion, Pool

log = logging.getLogger("expediente.db.migrador")

CARPETA_SQL = Path(__file__).parent / "sql"
_BLOQUEO = 4_101_970_311
_NOMBRE = re.compile(r"^(?:V(?P<version>\d+)|(?P<repetible>R))__(?P<descripcion>\w+)\.sql$")
_HISTORIAL = """
CREATE SCHEMA IF NOT EXISTS migraciones;
CREATE TABLE IF NOT EXISTS migraciones.historial (
    archivo     TEXT PRIMARY KEY,
    huella      TEXT NOT NULL,
    aplicado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class ErrorMigracion(RuntimeError):
    """Los archivos de migración no son consistentes con lo que ya se aplicó."""


@dataclass(frozen=True)
class Migracion:
    archivo: str
    version: int | None  # None: repetible
    sql: str

    @property
    def huella(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def leer_migraciones(carpeta: Path = CARPETA_SQL) -> list[Migracion]:
    """Migraciones de la carpeta: primero las versionadas en orden y luego las repetibles por nombre."""
    migraciones: list[Migracion] = []
    for ruta in carpeta.glob("*.sql"):
        nombre = _NOMBRE.match(ruta.name)
        if nombre is None:
            raise ErrorMigracion(f"{ruta.name}: el nombre debe ser V<n>__descripcion.sql o R__descripcion.sql")
        version = int(nombre["version"]) if nombre["version"] else None
        migraciones.append(Migracion(ruta.name, version, ruta.read_text(encoding="utf-8")))
    versiones = [m.version for m in migraciones if m.version is not None]
    if len(versiones) != len(set(versiones)):
        raise ErrorMigracion("Hay dos migraciones con el mismo número de versión")
    return sorted(migraciones, key=lambda m: (m.version is None, m.version or 0, m.archivo))


async def migrar(pool: Pool, carpeta: Path = CARPETA_SQL) -> list[str]:
    """Aplica las migraciones pendientes en una sola transacción y devuelve los archivos aplicados."""
    migraciones = leer_migraciones(carpeta)
    aplicadas: list[str] = []
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_BLOQUEO,))
        await _ejecutar(conn, _HISTORIAL)
        historial = {f["archivo"]: f["huella"] for f in await (await conn.execute("SELECT archivo, huella FROM migraciones.historial")).fetchall()}
        for migracion in migraciones:
            huella = historial.get(migracion.archivo)
            if huella == migracion.huella:
                continue
            if huella is not None and migracion.version is not None:
                raise ErrorMigracion(f"{migracion.archivo} cambió después de aplicarse: crea una migración nueva en su lugar")
            await _ejecutar(conn, migracion.sql)
            await conn.execute(
                """INSERT INTO migraciones.historial (archivo, huella) VALUES (%s, %s)
                   ON CONFLICT (archivo) DO UPDATE SET huella = EXCLUDED.huella, aplicado_en = now()""",
                (migracion.archivo, migracion.huella),
            )
            aplicadas.append(migracion.archivo)
            log.info("Migración aplicada", extra={"archivo": migracion.archivo})
    return aplicadas


async def _ejecutar(conn: Conexion, sql: str) -> None:
    """Ejecuta un guion con varias sentencias (protocolo simple, sin parámetros ni preparación)."""
    async with conn.cursor() as cur:
        await cur.execute(sql.encode(), prepare=False)
