"""Sondas del contenedor."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from psycopg import Error as ErrorPostgres
from psycopg_pool import PoolTimeout

from .dependencias import ServiciosDep

router = APIRouter(include_in_schema=False)


@router.get("/healthz")
async def vivo() -> dict[str, str]:
    return {"estado": "ok"}


@router.get("/readyz")
async def listo(servicios: ServiciosDep) -> dict[str, str]:
    """La réplica recibe tráfico solo si puede consultar la base de datos."""
    try:
        async with servicios.pool.connection(timeout=3) as conn:
            await conn.execute("SELECT 1")
    except (ErrorPostgres, PoolTimeout) as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "PostgreSQL no responde") from exc
    return {"estado": "ok"}
