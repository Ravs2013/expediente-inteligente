"""Reglas de la constancia de saldo deudor (compra de deuda)."""

from __future__ import annotations

from datetime import date

from ..valores import fmt_fecha, fmt_monto, plural, solo_digitos, sumar_dias_habiles
from .modelo import DocumentoEvaluable, Regla, Solicitud, reglas_de_identidad

DIAS_HABILES_DESEMBOLSO = 2
DIGITOS_CCI = 20


def reglas_constancia(solicitud: Solicitud, constancia: DocumentoEvaluable, hoy: date) -> list[Regla]:
    reglas = reglas_de_identidad(solicitud, constancia, "de la constancia")
    vigencia = constancia.fecha("vigencia")
    if vigencia:
        desembolso = sumar_dias_habiles(hoy, DIAS_HABILES_DESEMBOLSO)
        detalle = f"Vigente hasta {fmt_fecha(vigencia)}; desembolso estimado {fmt_fecha(desembolso)}."
        reglas.append(
            Regla.segun(vigencia >= desembolso, "vigencia", "Constancia vigente al desembolso", si=detalle, no=detalle, norma="Requisito de compra de deuda")
        )
    digitos = len(solo_digitos(constancia.valor("cci_pago")))
    reglas.append(
        Regla.segun(
            digitos == DIGITOS_CCI,
            "cci",
            f"CCI de pago con {DIGITOS_CCI} dígitos",
            si="Listo para el abono a la entidad acreedora.",
            no=f"El CCI tiene {plural(digitos, 'dígito')}.",
        )
    )
    saldo = constancia.monto("saldo_deudor")
    if saldo is not None and solicitud.monto:
        detalle = f"Solicitado {fmt_monto(solicitud.monto)}; saldo {fmt_monto(saldo)}."
        reglas.append(Regla.segun(solicitud.monto >= saldo, "cobertura", "Monto solicitado cubre el saldo", si=detalle, no=detalle))
    return reglas
