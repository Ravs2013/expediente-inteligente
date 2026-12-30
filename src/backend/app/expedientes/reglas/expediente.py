"""Reglas del expediente completo: suficiencia documental, capacidad de pago y consistencia entre documentos."""

from __future__ import annotations

from datetime import date

from ..dominio import RATIO_MAXIMO, TEA_EVALUACION
from ..valores import cuota, fmt_fecha, fmt_monto, fmt_porcentaje, plural, similitud_nombres
from .modelo import DocumentoEvaluable, Regla, Solicitud

RECIBOS_MINIMOS = 3
BOLETAS_PEDIDAS = 2
_PROCESOS_DE_CREDITO = frozenset({"prestamo_personal", "compra_deuda"})


def reglas_del_expediente(solicitud: Solicitud, documentos: list[DocumentoEvaluable]) -> list[Regla]:
    boletas = [d for d in documentos if d.tipo == "boleta_pago"]
    recibos = [d for d in documentos if d.tipo == "recibo_honorarios"]
    constancias = [d for d in documentos if d.tipo == "constancia_deuda"]
    candidatas = [
        *(_sustento(boletas, recibos) if solicitud.proceso in _PROCESOS_DE_CREDITO else []),
        _constancia_presente(solicitud, constancias),
        _capacidad(solicitud, boletas or recibos, constancias),
        _misma_persona(documentos),
    ]
    return [regla for regla in candidatas if regla is not None]


def _sustento(boletas: list[DocumentoEvaluable], recibos: list[DocumentoEvaluable]) -> list[Regla]:
    if not boletas and not recibos:
        return [
            Regla(
                "sustento",
                "Sustento de ingresos presente",
                "falla",
                "No se recibió boleta de pago ni recibo por honorarios.",
                "Requisito documental del producto",
            )
        ]
    if boletas:
        if len(boletas) >= BOLETAS_PEDIDAS:
            return []
        return [
            Regla(
                "cantidad_boletas",
                "Dos últimas boletas de pago",
                "alerta",
                "Se recibió 1 boleta y el requisito son las 2 últimas. El analista decide si basta con la evidencia actual.",
                "Requisito del préstamo personal",
            )
        ]
    fechas: list[date] = sorted({f for r in recibos if (f := r.fecha("fecha_emision"))})
    recibidos = plural(len(recibos), "recibo") + (f" ({', '.join(fmt_fecha(f) for f in fechas)})" if fechas else "")
    return [
        Regla.segun(
            len(recibos) >= RECIBOS_MINIMOS,
            "suficiencia",
            "Sustento suficiente de ingresos independientes",
            si=f"{recibidos}. Cumple la política.",
            no=f"{recibidos}. La política requiere {RECIBOS_MINIMOS} recibos de los últimos 6 meses o la declaración anual de renta.",
            norma="Política de evaluación del back office",
        )
    ]


def _constancia_presente(solicitud: Solicitud, constancias: list[DocumentoEvaluable]) -> Regla | None:
    if solicitud.proceso != "compra_deuda" or constancias:
        return None
    return Regla("constancia", "Constancia de deuda presente", "falla", "La compra de deuda requiere la constancia de saldo de la otra entidad.")


def _capacidad(solicitud: Solicitud, sustentos: list[DocumentoEvaluable], constancias: list[DocumentoEvaluable]) -> Regla | None:
    """La cuota estimada sobre el mayor entre el monto pedido y los saldos no supera el máximo del ingreso neto."""
    netos = [neto for d in sustentos if (neto := d.monto("neto")) is not None]
    if not netos or not solicitud.monto or not solicitud.plazo_meses:
        return None
    ingreso = sum(netos) / len(netos)
    if ingreso <= 0:
        return None
    saldos = sum(c.monto("saldo_deudor") or 0.0 for c in constancias)
    cuota_estimada = cuota(max(solicitud.monto, saldos), TEA_EVALUACION, solicitud.plazo_meses)
    ratio = cuota_estimada / ingreso
    detalle = (
        f"Cuota estimada de {fmt_monto(cuota_estimada)} ({solicitud.plazo_meses} meses, TEA de evaluación {fmt_porcentaje(TEA_EVALUACION)}): "
        f"{ratio * 100:.1f} % del ingreso neto; máximo {fmt_porcentaje(RATIO_MAXIMO)}."
    )
    return Regla.segun(
        ratio <= RATIO_MAXIMO,
        "capacidad",
        "Capacidad de pago (cuota sobre ingreso neto)",
        si=detalle,
        no=detalle,
        norma=f"Referencia de endeudamiento: hasta {fmt_porcentaje(RATIO_MAXIMO)} del ingreso neto",
    )


def _misma_persona(documentos: list[DocumentoEvaluable]) -> Regla | None:
    titulares = [d.valor("titular") for d in documentos if d.valor("titular") and d.tipo != "reclamo"]
    if len(titulares) < 2:
        return None
    distinto = next((t for t in titulares[1:] if similitud_nombres(titulares[0], t) < 0.99), None)
    return Regla.segun(
        distinto is None,
        "cruce",
        "Todos los documentos pertenecen a la misma persona",
        si="Titular consistente entre documentos.",
        no=f"Titulares distintos: {titulares[0]} y {distinto}.",
    )
