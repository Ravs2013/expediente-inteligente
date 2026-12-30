"""Consultas SQL de las herramientas, todas sobre las vistas del esquema ``mcp``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from .datos import Lector
from .errores import ErrorHerramienta

type Respuesta = dict[str, Any]
type Agrupacion = Literal["proceso", "resultado", "canal", "semana", "mes"]

_COLUMNAS = """id, proceso_nombre AS proceso, estado, etapa_actual, resultado, recomendacion, motivo, canal, region, cliente_iniciales, monto,
    creado_en, procesado_en, cerrado_en, sla_vence, sla_en_riesgo, documentos, reglas_fallidas, reglas_alerta, tipo_error, decision_final"""
_GRUPOS: dict[Agrupacion, str] = {
    "proceso": "proceso",
    "resultado": "resultado",
    "canal": "canal",
    "semana": "to_char(date_trunc('week', fecha), 'YYYY-MM-DD')",
    "mes": "to_char(fecha, 'YYYY-MM')",
}


def _fecha_de_ingreso(alias: str = "") -> str:
    return f"({alias}creado_en AT TIME ZONE 'America/Lima')::date"


@dataclass
class Filtro:
    """Condiciones de un ``WHERE`` con sus parámetros. Los nombres de columna salen del código, nunca de la solicitud."""

    condiciones: list[str] = field(default_factory=lambda: ["TRUE"])
    parametros: list[Any] = field(default_factory=list)

    def igual(self, columna: str, valor: Any | None) -> Filtro:
        return self._agregar(f"{columna} = %s", valor)

    def entre(self, columna: str, desde: str | None, hasta: str | None) -> Filtro:
        return self._agregar(f"{columna} >= %s::date", desde)._agregar(f"{columna} <= %s::date", hasta)

    def si(self, condicion: str, *, aplica: bool) -> Filtro:
        if aplica:
            self.condiciones.append(condicion)
        return self

    def _agregar(self, condicion: str, valor: Any | None) -> Filtro:
        if valor is not None:
            self.condiciones.append(condicion)
            self.parametros.append(valor)
        return self

    def __str__(self) -> str:
        return " AND ".join(self.condiciones)


class Consultas:
    def __init__(self, lector: Lector) -> None:
        self._lector = lector

    # ------------------------------------------------------------------ expedientes
    async def buscar(self, *, proceso: str | None, estado: str | None, desde: str | None, hasta: str | None, en_riesgo: bool, limite: int) -> Respuesta:
        filtro = Filtro().igual("proceso", proceso).igual("estado", estado).entre(_fecha_de_ingreso(), desde, hasta).si("sla_en_riesgo", aplica=en_riesgo)
        filas = await self._lector.filas(
            f"SELECT {_COLUMNAS}, count(*) OVER () AS total FROM mcp.expedientes WHERE {filtro} ORDER BY creado_en DESC LIMIT %s",
            [*filtro.parametros, limite],
        )
        total = filas[0]["total"] if filas else 0
        return {"total": total, "devueltos": len(filas), "items": [{k: v for k, v in f.items() if k != "total"} for f in filas]}

    async def detalle(self, expediente_id: str) -> Respuesta:
        expediente = await self._lector.fila(f"SELECT {_COLUMNAS}, tipos_documento, intentos FROM mcp.expedientes WHERE id = %s", [expediente_id])
        if expediente is None:
            raise _no_encontrado(expediente_id)
        reglas = await self._lector.filas(
            """SELECT grupo, nombre, estado, detalle, norma FROM mcp.reglas WHERE expediente_id = %s
               ORDER BY array_position(ARRAY['falla', 'alerta', 'ok', 'na'], estado) LIMIT 25""",
            [expediente_id],
        )
        eventos = await self._lector.filas(
            "SELECT ts, etapa, estado, mensaje, tipo_error, proveedor FROM mcp.eventos WHERE expediente_id = %s ORDER BY ts DESC LIMIT 8", [expediente_id]
        )
        return {"expediente": expediente, "reglas": reglas, "eventos_recientes": eventos}

    async def historial(self, expediente_id: str, limite: int) -> Respuesta:
        eventos = await self._lector.filas(
            """SELECT ts, etapa, estado, mensaje, duracion_ms, intento, tipo_error, proveedor FROM mcp.eventos
               WHERE expediente_id = %s ORDER BY ts LIMIT %s""",
            [expediente_id, limite],
        )
        if not eventos:
            raise _no_encontrado(expediente_id)
        return {"expediente_id": expediente_id, "eventos": eventos}

    async def sla_en_riesgo(self, horas: int, limite: int) -> Respuesta:
        filas = await self._lector.filas(
            f"""SELECT {_COLUMNAS}, round(EXTRACT(EPOCH FROM sla_vence - now()) / 3600.0, 1) AS horas_restantes FROM mcp.expedientes
                WHERE cerrado_en IS NULL AND sla_vence < now() + make_interval(hours => %s) ORDER BY sla_vence LIMIT %s""",
            [horas, limite],
        )
        return {"horas": horas, "items": filas}

    # ------------------------------------------------------------------ indicadores
    async def reglas_fallidas(self, *, proceso: str | None, desde: str | None, hasta: str | None, limite: int) -> Respuesta:
        filtro = Filtro().si("r.estado IN ('falla', 'alerta')", aplica=True).igual("e.proceso", proceso).entre(_fecha_de_ingreso("e."), desde, hasta)
        filas = await self._lector.filas(
            f"""SELECT r.nombre AS regla, r.estado, count(DISTINCT r.expediente_id) AS expedientes,
                       (array_agg(DISTINCT r.expediente_id))[1:3] AS ejemplos, max(r.norma) AS norma
                FROM mcp.reglas r JOIN mcp.expedientes e ON e.id = r.expediente_id
                WHERE {filtro} GROUP BY r.nombre, r.estado ORDER BY expedientes DESC, regla LIMIT %s""",
            [*filtro.parametros, limite],
        )
        return {"items": filas}

    async def estadisticas(self, *, agrupar_por: Agrupacion, proceso: str | None, desde: str | None, hasta: str | None) -> Respuesta:
        filtro = Filtro().igual("proceso", proceso).entre("fecha", desde, hasta)
        filas = await self._lector.filas(
            f"""SELECT {_GRUPOS[agrupar_por]} AS grupo, count(*) AS expedientes, count(*) FILTER (WHERE cerrado) AS cerrados,
                       avg((resultado = 'Directo')::int) FILTER (WHERE resultado NOT IN ('En proceso', 'Error')) AS tasa_directo,
                       avg(dentro_sla::int) AS tasa_sla, avg(retrabajo::int) AS tasa_retrabajo,
                       avg(minutos_revision) FILTER (WHERE cerrado) AS minutos_revision, avg(horas_ciclo) FILTER (WHERE cerrado) AS horas_ciclo,
                       avg(segundos_pipeline) AS segundos_pipeline, sum(monto) AS monto_total
                FROM mcp.indicadores WHERE {filtro} GROUP BY 1 ORDER BY 1""",
            filtro.parametros,
        )
        return {"agrupado_por": agrupar_por, "grupos": filas, "nota": "Las tasas van de 0 a 1; los promedios de revisión y ciclo son de expedientes cerrados."}

    async def rendimiento(self, *, desde: str | None, hasta: str | None) -> Respuesta:
        filtro = Filtro().entre("fecha", desde, hasta)
        etapas = await self._lector.filas(
            f"""SELECT etapa, count(*) AS ejecuciones, avg(duracion_s) AS duracion_media_s, avg(respaldo::int) AS tasa_respaldo,
                       avg((estado = 'Con error')::int) AS tasa_error
                FROM mcp.etapas WHERE {filtro} GROUP BY etapa ORDER BY min(orden)""",
            filtro.parametros,
        )
        llamadas = await self._lector.filas(
            f"""SELECT proveedor, resultado, tipo_error, count(*) AS llamadas, avg(duracion_ms) AS duracion_media_ms
                FROM mcp.llamadas_modelo WHERE {filtro} GROUP BY 1, 2, 3 ORDER BY llamadas DESC LIMIT 20""",
            filtro.parametros,
        )
        return {"etapas": etapas, "llamadas_por_proveedor": llamadas}

    async def carga_analistas(self) -> Respuesta:
        return {"items": await self._lector.filas("SELECT * FROM mcp.carga_analistas ORDER BY expedientes DESC LIMIT 40")}


def _no_encontrado(expediente_id: str) -> ErrorHerramienta:
    return ErrorHerramienta("no_encontrado", f"No existe el expediente {expediente_id}.", sugerencia="Verifica el número con buscar_expedientes.")
