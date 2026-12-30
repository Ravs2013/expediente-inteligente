"""Cuentas de usuario en PostgreSQL (``acceso.usuarios``)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.errors import UniqueViolation

from ..db.conexion import Pool
from .modelos import Rol, Usuario

_COLUMNAS = "usuario, nombre, rol, equipo, clave_hash, clave_temporal, activo, version_sesion, intentos_fallidos, bloqueado_hasta, creado_en, ultimo_acceso"


class CuentaDuplicada(ValueError):
    """Ya existe una cuenta con ese nombre de usuario."""


@dataclass(frozen=True)
class Cuenta:
    """Fila de ``acceso.usuarios``."""

    usuario: str
    nombre: str
    rol: Rol
    equipo: str | None
    clave_hash: str
    clave_temporal: bool
    activo: bool
    version_sesion: int
    intentos_fallidos: int
    bloqueado_hasta: datetime | None
    creado_en: datetime
    ultimo_acceso: datetime | None

    @classmethod
    def desde_fila(cls, fila: dict[str, Any]) -> Cuenta:
        return cls(**{**fila, "rol": Rol(fila["rol"])})

    def como_usuario(self, request_id: str) -> Usuario:
        return Usuario(self.usuario, self.nombre, self.rol, self.equipo, request_id)

    def resumen(self) -> dict[str, Any]:
        """Datos visibles en la administración de cuentas."""
        return {
            "usuario": self.usuario,
            "nombre": self.nombre,
            "rol": self.rol.value,
            "rol_nombre": self.rol.nombre,
            "equipo": self.equipo,
            "activo": self.activo,
            "clave_temporal": self.clave_temporal,
            "creado_en": self.creado_en.isoformat(),
            "ultimo_acceso": self.ultimo_acceso.isoformat() if self.ultimo_acceso else None,
        }


class RepositorioCuentas:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    async def existe_alguna(self) -> bool:
        async with self._pool.connection() as conn:
            return await (await conn.execute("SELECT 1 FROM acceso.usuarios LIMIT 1")).fetchone() is not None

    async def obtener(self, usuario: str) -> Cuenta | None:
        async with self._pool.connection() as conn:
            fila = await (await conn.execute(f"SELECT {_COLUMNAS} FROM acceso.usuarios WHERE usuario = %s", (usuario,))).fetchone()
        return Cuenta.desde_fila(fila) if fila else None

    async def listar(self) -> list[Cuenta]:
        async with self._pool.connection() as conn:
            filas = await (await conn.execute(f"SELECT {_COLUMNAS} FROM acceso.usuarios ORDER BY activo DESC, nombre")).fetchall()
        return [Cuenta.desde_fila(f) for f in filas]

    async def crear(self, usuario: str, nombre: str, rol: Rol, equipo: str | None, clave_hash: str, *, temporal: bool, creado_por: str) -> Cuenta:
        try:
            async with self._pool.connection() as conn:
                fila = await (
                    await conn.execute(
                        f"""INSERT INTO acceso.usuarios (usuario, nombre, rol, equipo, clave_hash, clave_temporal, creado_por)
                            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING {_COLUMNAS}""",
                        (usuario, nombre, rol.value, equipo, clave_hash, temporal, creado_por),
                    )
                ).fetchone()
        except UniqueViolation as exc:
            raise CuentaDuplicada(f"Ya existe la cuenta «{usuario}».") from exc
        assert fila is not None
        return Cuenta.desde_fila(fila)

    async def cambiar_clave(self, usuario: str, clave_hash: str, *, temporal: bool) -> Cuenta | None:
        """Guarda la contraseña, desbloquea la cuenta e invalida sus sesiones."""
        return await self._actualizar(
            usuario,
            "clave_hash = %s, clave_temporal = %s, version_sesion = version_sesion + 1, intentos_fallidos = 0, bloqueado_hasta = NULL",
            (clave_hash, temporal),
        )

    async def actualizar(self, usuario: str, *, nombre: str, rol: Rol, equipo: str | None, activo: bool) -> Cuenta | None:
        """Actualiza los datos de la cuenta. Desactivarla invalida sus sesiones."""
        return await self._actualizar(
            usuario,
            "nombre = %s, rol = %s, equipo = %s, activo = %s, version_sesion = version_sesion + CASE WHEN %s THEN 0 ELSE 1 END",
            (nombre, rol.value, equipo, activo, activo),
        )

    async def registrar_fallo(self, usuario: str, *, umbral: int, minutos: int) -> None:
        """Suma un intento fallido y bloquea la cuenta al alcanzar el umbral."""
        await self._actualizar(
            usuario,
            """intentos_fallidos = CASE WHEN intentos_fallidos + 1 >= %s THEN 0 ELSE intentos_fallidos + 1 END,
               bloqueado_hasta = CASE WHEN intentos_fallidos + 1 >= %s THEN now() + make_interval(mins => %s) ELSE bloqueado_hasta END""",
            (umbral, umbral, minutos),
        )

    async def registrar_acceso(self, usuario: str) -> None:
        await self._actualizar(usuario, "intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = now()", ())

    async def _actualizar(self, usuario: str, asignaciones: str, valores: tuple[Any, ...]) -> Cuenta | None:
        async with self._pool.connection() as conn:
            fila = await (
                await conn.execute(
                    f"UPDATE acceso.usuarios SET {asignaciones}, actualizado_en = now() WHERE usuario = %s RETURNING {_COLUMNAS}",
                    (*valores, usuario),
                )
            ).fetchone()
        return Cuenta.desde_fila(fila) if fila else None
