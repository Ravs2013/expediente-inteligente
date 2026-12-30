"""Reglas de la póliza externa que reemplaza al seguro de desgravamen."""

from __future__ import annotations

from datetime import date

from ..dominio import UMBRAL_REVISION
from ..valores import fmt_fecha, fmt_monto, normalizar, sumar_meses
from .modelo import DocumentoEvaluable, Regla, Solicitud, reglas_de_identidad

COBERTURAS_MINIMAS = {
    "MUERTE NATURAL": "Muerte natural",
    "MUERTE ACCIDENTAL": "Muerte accidental",
    "INVALIDEZ": "Invalidez total y permanente",
}
DIAS_PRIMA_AL_DIA = 35


def reglas_poliza(solicitud: Solicitud, poliza: DocumentoEvaluable, hoy: date) -> list[Regla]:
    reglas = reglas_de_identidad(solicitud, poliza, "de la póliza")
    fin = poliza.fecha("vigencia_fin")
    if fin and solicitud.plazo_restante_meses:
        fin_credito = sumar_meses(hoy, solicitud.plazo_restante_meses)
        detalle = f"Póliza hasta {fmt_fecha(fin)}; crédito hasta {fmt_fecha(fin_credito)}."
        reglas.append(Regla.segun(fin >= fin_credito, "vigencia", "Vigencia cubre el plazo del crédito", si=detalle, no=detalle))
    suma = poliza.monto("suma_asegurada")
    if suma is not None and solicitud.saldo_credito:
        saldo = solicitud.saldo_credito
        reglas.append(
            Regla.segun(
                suma >= saldo,
                "suma",
                "Suma asegurada cubre el saldo del crédito",
                si=f"{fmt_monto(suma)} cubre el saldo de {fmt_monto(saldo)}.",
                no=f"{fmt_monto(suma)} no cubre el saldo de {fmt_monto(saldo)} (faltan {fmt_monto(saldo - suma)}).",
                norma="Condición del endoso: mismas coberturas y monto",
            )
        )
    reglas.append(_coberturas(poliza))
    if solicitud.credito:
        reglas.append(
            Regla.segun(
                solicitud.credito in str(poliza.valor("credito_asociado") or ""),
                "endoso",
                "Endoso de cesión de derechos al crédito correcto",
                si=f"Cede derechos sobre el crédito {solicitud.credito}.",
                no="El endoso no identifica el crédito del cliente.",
            )
        )
    reglas.append(_firmas(poliza))
    ultimo_pago = poliza.fecha("ultimo_pago")
    if ultimo_pago:
        detalle = f"Último pago el {fmt_fecha(ultimo_pago)}."
        reglas.append(Regla.segun((hoy - ultimo_pago).days <= DIAS_PRIMA_AL_DIA, "prima", "Prima al día", si=detalle, no=detalle))
    return reglas


def _coberturas(poliza: DocumentoEvaluable) -> Regla:
    coberturas = poliza.valor("coberturas")
    lista = coberturas if isinstance(coberturas, list) else str(coberturas or "").replace(";", ",").split(",")
    contratadas = " | ".join(normalizar(c) for c in lista)
    faltan = [nombre for clave, nombre in COBERTURAS_MINIMAS.items() if clave not in contratadas]
    return Regla.segun(
        not faltan,
        "coberturas",
        "Coberturas mínimas equivalentes",
        si="Muerte natural, muerte accidental e invalidez total y permanente.",
        no=f"Faltan: {', '.join(faltan)}.",
        norma="Equivalencia con el seguro de desgravamen",
    )


def _firmas(poliza: DocumentoEvaluable) -> Regla:
    nombre = "Firmas del asegurado y de la aseguradora"
    if poliza.valor("firmas_presentes") is False:
        return Regla("firmas", nombre, "falla", "No se detectan las firmas requeridas.")
    confianza = poliza.confianza("firmas_presentes") or 0.0
    return Regla.segun(
        confianza >= UMBRAL_REVISION,
        "firmas",
        nombre,
        si="Firmas presentes.",
        no=f"Firmas detectadas con confianza de {round(confianza * 100)} %: requieren verificación visual.",
        si_no="alerta",
    )
