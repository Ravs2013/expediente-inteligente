"""Reglas de un reclamo: plazo legal, consistencia de los montos y medidas inmediatas."""

from __future__ import annotations

from datetime import date

from ..dominio import SLA_RECLAMO_DIAS_HABILES
from ..valores import a_numero, dias_habiles_entre, fmt_fecha, fmt_monto, plural, sumar_dias_habiles
from .modelo import DocumentoEvaluable, Regla, Solicitud, reglas_de_identidad

DIAS_PARA_ALERTAR = 12
TOLERANCIA = 0.5


def vencimiento(reclamo: DocumentoEvaluable | None, hoy: date) -> tuple[date, date]:
    """(fecha de presentación, fecha límite de respuesta) del reclamo."""
    presentado: date = (reclamo.fecha("fecha_presentacion") if reclamo else None) or hoy
    return presentado, sumar_dias_habiles(presentado, SLA_RECLAMO_DIAS_HABILES)


def operaciones(reclamo: DocumentoEvaluable) -> list[dict[str, object]]:
    movimientos = reclamo.valor("movimientos")
    return [m for m in movimientos if isinstance(m, dict)] if isinstance(movimientos, list) else []


def reglas_reclamo(solicitud: Solicitud, reclamo: DocumentoEvaluable, hoy: date) -> list[Regla]:
    reglas = reglas_de_identidad(solicitud, reclamo, "del reclamo")
    presentado, limite = vencimiento(reclamo, hoy)
    usados = dias_habiles_entre(presentado, hoy)
    detalle = f"Presentado el {fmt_fecha(presentado)}; vence el {fmt_fecha(limite)} ({SLA_RECLAMO_DIAS_HABILES} días hábiles). Transcurridos: {usados}."
    reglas.append(
        Regla.segun(
            usados < DIAS_PARA_ALERTAR,
            "plazo",
            "Plazo legal de respuesta",
            si=detalle,
            no=detalle,
            norma="Resolución SBS N.° 04036-2022, Reglamento de Gestión de Reclamos y Requerimientos",
            si_no="alerta",
        )
    )
    movimientos, total = operaciones(reclamo), reclamo.monto("monto_reclamado")
    if movimientos and total is not None:
        suma = sum(a_numero(m.get("importe")) or 0.0 for m in movimientos)
        detalle = f"{plural(len(movimientos), 'operación', 'operaciones')} por {fmt_monto(suma)}; total declarado {fmt_monto(total)}."
        reglas.append(
            Regla.segun(abs(suma - total) < TOLERANCIA, "montos", "Operaciones detalladas cuadran con el total", si=detalle, no=detalle, si_no="alerta")
        )
    if solicitud.tarjeta:
        detalle = f"Tarjeta terminada en {solicitud.tarjeta}."
        reglas.append(
            Regla.segun(
                solicitud.tarjeta in str(reclamo.valor("producto") or ""),
                "producto",
                "Producto identificado y del titular",
                si=detalle,
                no=detalle,
                si_no="alerta",
            )
        )
    reglas.append(
        Regla.segun(
            bool(reclamo.valor("bloqueo_reportado")),
            "bloqueo",
            "Bloqueo preventivo registrado",
            si="El cliente declara el bloqueo; se verifica en el sistema de tarjetas.",
            no="Sin evidencia de bloqueo: se recomienda bloquear de inmediato.",
            si_no="alerta",
        )
    )
    reglas.append(
        Regla.segun(
            bool(reclamo.valor("contacto")),
            "contacto",
            "Medio de respuesta disponible",
            si="Medio de contacto identificado.",
            no="Falta un medio de contacto.",
            si_no="alerta",
        )
    )
    return reglas
