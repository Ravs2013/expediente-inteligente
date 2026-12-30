"""Conversaciones del asistente en PostgreSQL (esquema ``asistente``).

Los textos se guardan con los datos personales enmascarados. Solo los turnos muestreados para la evaluación en línea
conservan además sus fuentes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from psycopg.types.json import Jsonb

from ..db.conexion import Pool


@dataclass(frozen=True)
class Turno:
    """Registro de un turno de chat."""

    turno_id: str
    hilo_id: str
    usuario_hash: str
    rol: str
    intencion: str | None
    pregunta: str
    respuesta: str
    latencia_ms: int
    version_prompts: str
    herramientas: list[dict[str, Any]] = field(default_factory=list)
    contexto: list[dict[str, Any]] | None = None
    citas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0
    motivo_bloqueo: str | None = None

    @property
    def muestreado(self) -> bool:
        return self.contexto is not None


class RepositorioConversaciones(Protocol):
    async def reclamar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        """Registra al dueño de un hilo nuevo o verifica que el hilo pertenezca al usuario."""
        ...

    async def guardar_turno(self, turno: Turno) -> None: ...

    async def valorar(self, turno_id: str, usuario_hash: str, valor: int, comentario: str | None) -> bool:
        """Guarda la valoración de un turno propio; ``False`` si el turno no pertenece al usuario."""
        ...

    async def eliminar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        """Elimina una conversación propia con sus turnos y valoraciones."""
        ...

    async def turnos_por_evaluar(self, limite: int) -> list[dict[str, Any]]: ...

    async def guardar_evaluacion(self, turno_id: str, evaluacion: dict[str, Any]) -> None: ...

    async def eliminar_anteriores(self, dias: int) -> list[str]:
        """Elimina las conversaciones sin actividad en el plazo y devuelve sus identificadores."""
        ...


class ConversacionesPostgres:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    async def reclamar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """INSERT INTO asistente.hilos (hilo_id, usuario_hash) VALUES (%s, %s)
                   ON CONFLICT (hilo_id) DO UPDATE SET actualizado_en = now() WHERE hilos.usuario_hash = EXCLUDED.usuario_hash
                   RETURNING hilo_id""",
                (hilo_id, usuario_hash),
            )
            return await cur.fetchone() is not None

    async def guardar_turno(self, turno: Turno) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                """INSERT INTO asistente.turnos (turno_id, hilo_id, usuario_hash, rol, intencion, pregunta, respuesta, contexto, herramientas,
                       citas, latencia_ms, tokens_entrada, tokens_salida, costo_usd, bloqueado, motivo_bloqueo, version_prompts, muestreado)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    turno.turno_id,
                    turno.hilo_id,
                    turno.usuario_hash,
                    turno.rol,
                    turno.intencion,
                    turno.pregunta,
                    turno.respuesta,
                    Jsonb(turno.contexto) if turno.contexto is not None else None,
                    Jsonb(turno.herramientas),
                    turno.citas,
                    turno.latencia_ms,
                    turno.tokens_entrada,
                    turno.tokens_salida,
                    turno.costo_usd,
                    turno.motivo_bloqueo is not None,
                    turno.motivo_bloqueo,
                    turno.version_prompts,
                    turno.muestreado,
                ),
            )

    async def valorar(self, turno_id: str, usuario_hash: str, valor: int, comentario: str | None) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """INSERT INTO asistente.valoraciones (turno_id, usuario_hash, valor, comentario)
                   SELECT turno_id, usuario_hash, %s, %s FROM asistente.turnos WHERE turno_id = %s AND usuario_hash = %s
                   ON CONFLICT (turno_id, usuario_hash) DO UPDATE SET valor = EXCLUDED.valor, comentario = EXCLUDED.comentario, creado_en = now()
                   RETURNING turno_id""",
                (valor, comentario, turno_id, usuario_hash),
            )
            return await cur.fetchone() is not None

    async def eliminar_hilo(self, hilo_id: str, usuario_hash: str) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute("DELETE FROM asistente.hilos WHERE hilo_id = %s AND usuario_hash = %s RETURNING hilo_id", (hilo_id, usuario_hash))
            return await cur.fetchone() is not None

    async def turnos_por_evaluar(self, limite: int) -> list[dict[str, Any]]:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """SELECT turno_id, intencion, pregunta, respuesta, contexto FROM asistente.turnos
                   WHERE muestreado AND evaluacion IS NULL AND creado_en > now() - interval '3 days' ORDER BY creado_en LIMIT %s""",
                (limite,),
            )
            return await cur.fetchall()

    async def guardar_evaluacion(self, turno_id: str, evaluacion: dict[str, Any]) -> None:
        async with self._pool.connection() as conn:
            await conn.execute("UPDATE asistente.turnos SET evaluacion = %s WHERE turno_id = %s", (Jsonb(evaluacion), turno_id))

    async def eliminar_anteriores(self, dias: int) -> list[str]:
        async with self._pool.connection() as conn:
            cur = await conn.execute("DELETE FROM asistente.hilos WHERE actualizado_en < now() - make_interval(days => %s) RETURNING hilo_id", (dias,))
            return [f["hilo_id"] for f in await cur.fetchall()]
