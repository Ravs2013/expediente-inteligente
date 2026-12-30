"""Catálogo de herramientas MCP.

Son pocas y ninguna escribe. Cada descripción está dirigida al modelo: cuándo usarla, qué devuelve y qué no incluye.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .consultas import Agrupacion, Consultas
from .servicio import Servicio

SOLO_LECTURA = ToolAnnotations(read_only_hint=True, idempotent_hint=True, destructive_hint=False, open_world_hint=False)

Proceso = Literal["prestamo_personal", "compra_deuda", "endoso_seguro", "reclamo"]
NOMBRES_DE_PROCESO: dict[Proceso, str] = {
    "prestamo_personal": "Préstamo personal",
    "compra_deuda": "Compra de deuda",
    "endoso_seguro": "Endoso de seguro",
    "reclamo": "Reclamo",
}
Estado = Literal["recibido", "procesando", "listo", "observado", "en_revision", "derivado", "cerrado", "error"]
Fecha = Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="Fecha AAAA-MM-DD, en hora de Lima")]
NumeroExpediente = Annotated[str, Field(pattern=r"^EXP-\d{4}-\d{6}$", description="Número de expediente, por ejemplo EXP-2026-000105")]
Limite = Annotated[int, Field(ge=1, le=25, description="Máximo de registros a devolver")]


def registrar(mcp: FastMCP, servicio: Servicio, consultas: Consultas) -> None:
    """Agrega las herramientas al servidor."""

    @mcp.tool(annotations=SOLO_LECTURA)
    async def buscar_expedientes(
        proceso: Proceso | None = None,
        estado: Estado | None = None,
        desde: Fecha = None,
        hasta: Fecha = None,
        solo_sla_en_riesgo: bool = False,
        limite: Limite = 15,
    ) -> dict[str, Any]:
        """Lista expedientes de la bandeja, del más reciente al más antiguo.

        Úsala para "qué expedientes están observados", "los de compra de deuda de hoy" o "cuáles fallaron". Devuelve número,
        proceso, estado, recomendación, motivo, reglas que fallan, canal, monto y SLA. El cliente aparece con iniciales.
        """
        return await servicio.ejecutar(
            "buscar_expedientes",
            consultas.buscar,
            proceso=proceso,
            estado=estado,
            desde=desde,
            hasta=hasta,
            en_riesgo=solo_sla_en_riesgo,
            limite=limite,
        )

    @mcp.tool(annotations=SOLO_LECTURA)
    async def obtener_expediente(expediente_id: NumeroExpediente) -> dict[str, Any]:
        """Detalle de un expediente: estado, recomendación y motivo, reglas con su detalle y norma, tipos de documento, error
        del pipeline si lo hubo y sus últimos eventos.

        Úsala cuando la pregunta menciona un número EXP-AAAA-NNNNNN o "ese expediente". No devuelve datos personales.
        """
        return await servicio.ejecutar("obtener_expediente", consultas.detalle, expediente_id=expediente_id)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def historial_expediente(expediente_id: NumeroExpediente, limite: Annotated[int, Field(ge=1, le=80)] = 40) -> dict[str, Any]:
        """Línea de tiempo completa de un expediente: cada etapa con su duración, reintentos, proveedor de IA que respondió y
        acciones de las personas.

        Úsala para "por qué tardó", "qué pasó con el expediente" o "falló Gemini en ese caso".
        """
        return await servicio.ejecutar("historial_expediente", consultas.historial, expediente_id=expediente_id, limite=limite)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def reglas_fallidas(proceso: Proceso | None = None, desde: Fecha = None, hasta: Fecha = None, limite: Limite = 10) -> dict[str, Any]:
        """Reglas de validación que más fallan o requieren criterio, con cuántos expedientes afectan y ejemplos.

        Úsala para "por qué se observan los expedientes" o "principales motivos de rechazo".
        """
        return await servicio.ejecutar("reglas_fallidas", consultas.reglas_fallidas, proceso=proceso, desde=desde, hasta=hasta, limite=limite)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def estadisticas_expedientes(
        agrupar_por: Agrupacion = "proceso", proceso: Proceso | None = None, desde: Fecha = None, hasta: Fecha = None
    ) -> dict[str, Any]:
        """Indicadores de los expedientes por grupo: cantidad, cerrados, tasa de procesamiento directo, cumplimiento de SLA,
        re-trabajo, minutos de revisión, horas de ciclo, segundos de pipeline y monto total.

        Úsala para contar, promediar y comparar procesos o periodos; no cuentes a mano los elementos de una lista.
        """
        nombre = NOMBRES_DE_PROCESO[proceso] if proceso else None
        return await servicio.ejecutar("estadisticas_expedientes", consultas.estadisticas, agrupar_por=agrupar_por, proceso=nombre, desde=desde, hasta=hasta)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def sla_en_riesgo(horas: Annotated[int, Field(ge=1, le=360, description="Horas hacia adelante")] = 24, limite: Limite = 15) -> dict[str, Any]:
        """Expedientes abiertos cuyo SLA ya venció o vence en las próximas horas, del más al menos urgente. En los reclamos el
        SLA es el plazo legal de respuesta.
        """
        return await servicio.ejecutar("sla_en_riesgo", consultas.sla_en_riesgo, horas=horas, limite=limite)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def rendimiento_pipeline(desde: Fecha = None, hasta: Fecha = None) -> dict[str, Any]:
        """Rendimiento del pipeline y de los proveedores de IA: por etapa, ejecuciones, duración media y tasas de respaldo y
        de error; por proveedor, llamadas correctas y con error según el tipo.

        Úsala para "qué etapa tarda más" o "cuánto falló Gemini esta semana".
        """
        return await servicio.ejecutar("rendimiento_pipeline", consultas.rendimiento, desde=desde, hasta=hasta)

    @mcp.tool(annotations=SOLO_LECTURA)
    async def carga_analistas() -> dict[str, Any]:
        """Expedientes abiertos por analista y estado, con cuántos tienen el SLA en riesgo y el más antiguo.

        Solo para supervisores: sirve para redistribuir la carga, no para evaluar personas.
        """
        return await servicio.ejecutar("carga_analistas", consultas.carga_analistas)
