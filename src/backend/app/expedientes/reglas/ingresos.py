"""Reglas de los documentos que sustentan ingresos: boletas de pago y recibos por honorarios."""

from __future__ import annotations

from datetime import date

from ..dominio import INGRESO_MINIMO
from ..valores import a_fecha, fmt_fecha, fmt_monto, meses_entre, normalizar, plural, ruc_valido, solo_digitos, sumar_meses
from .modelo import DocumentoEvaluable, Regla, Solicitud, reglas_de_identidad

ANTIGUEDAD_BOLETA_MESES = 2
ANTIGUEDAD_RECIBO_DIAS = 60
RETENCION_CUARTA = 0.08
TOLERANCIA = 0.5  # soles, por redondeo
_NORMA_RUC = "Algoritmo módulo 11 de SUNAT"


def reglas_boleta(solicitud: Solicitud, boleta: DocumentoEvaluable, hoy: date) -> list[Regla]:
    reglas = reglas_de_identidad(solicitud, boleta, "del documento")
    ruc = str(boleta.valor("ruc_empleador") or "")
    reglas.append(
        Regla.segun(
            ruc_valido(ruc),
            "ruc",
            "RUC del empleador válido",
            si=f"{ruc}: formato y dígito verificador correctos.",
            no=f"{ruc or 'Sin RUC'}: dígito verificador o formato incorrecto.",
            norma=_NORMA_RUC,
        )
    )
    reglas.append(_periodo(boleta, hoy))
    if (cuadre := _cuadre(boleta)) is not None:
        reglas.append(cuadre)
    neto = boleta.monto("neto")
    if neto is not None:
        detalle = f"{fmt_monto(neto)} frente a un mínimo de {fmt_monto(INGRESO_MINIMO)}."
        reglas.append(Regla.segun(neto >= INGRESO_MINIMO, "minimo", "Ingreso neto mínimo", si=detalle, no=detalle, norma="Requisito del préstamo personal"))
    if (contrato := _contrato(solicitud, boleta, hoy)) is not None:
        reglas.append(contrato)
    return reglas


def _periodo(boleta: DocumentoEvaluable, hoy: date) -> Regla:
    nombre, norma = f"Boleta reciente (últimos {ANTIGUEDAD_BOLETA_MESES} meses)", "Requisito documental del producto"
    periodo = boleta.fecha("periodo")
    if periodo is None:
        return Regla("periodo", nombre, "alerta", "No se pudo interpretar el periodo de la boleta.", norma)
    antiguedad = meses_entre(periodo, hoy)
    texto = f"Periodo {boleta.valor('periodo')}"
    return Regla.segun(
        antiguedad <= ANTIGUEDAD_BOLETA_MESES,
        "periodo",
        nombre,
        si=f"{texto}.",
        no=f"{texto}: tiene {antiguedad} meses de antigüedad. Se requieren las boletas más recientes.",
        norma=norma,
    )


def _cuadre(boleta: DocumentoEvaluable) -> Regla | None:
    ingresos, descuentos, neto = boleta.monto("total_ingresos"), boleta.monto("total_descuentos"), boleta.monto("neto")
    if ingresos is None or descuentos is None or neto is None:
        return None
    esperado = ingresos - descuentos
    operacion = f"{fmt_monto(ingresos)} menos {fmt_monto(descuentos)}"
    return Regla.segun(
        abs(esperado - neto) < TOLERANCIA,
        "cuadre",
        "Ingresos menos descuentos es igual al neto",
        si=f"{operacion} es {fmt_monto(neto)}.",
        no=f"{operacion} es {fmt_monto(esperado)}, pero el neto declarado es {fmt_monto(neto)} (diferencia {fmt_monto(neto - esperado)}). "
        "Posible alteración del documento.",
        norma="Control antifraude documental",
    )


def _contrato(solicitud: Solicitud, boleta: DocumentoEvaluable, hoy: date) -> Regla | None:
    """Un contrato a plazo fijo no bloquea el expediente, pero lo decide el analista."""
    contrato = boleta.valor("tipo_contrato")
    texto = normalizar(contrato)
    if not texto:
        return None
    if "FIJO" not in texto and "DETERMINADO" not in texto.replace("INDETERMINADO", ""):
        return Regla("contrato", "Estabilidad laboral", "ok", f"{contrato}.")
    vence = a_fecha(contrato)
    fin_prestamo = sumar_meses(hoy, solicitud.plazo_meses) if solicitud.plazo_meses else None
    detalle = "Contrato a plazo fijo" + (f" con vencimiento el {fmt_fecha(vence)}" if vence else "")
    if fin_prestamo and (vence is None or vence < fin_prestamo):
        detalle += f", antes del fin del préstamo ({fmt_fecha(fin_prestamo)})"
    return Regla(
        "contrato", "Estabilidad laboral frente al plazo", "alerta", f"{detalle}. Requiere el criterio del analista.", "Política de evaluación del back office"
    )


def reglas_recibo(solicitud: Solicitud, recibo: DocumentoEvaluable, hoy: date) -> list[Regla]:
    reglas = reglas_de_identidad(solicitud, recibo, "del recibo")
    ruc = solo_digitos(recibo.valor("ruc_emisor"))
    reglas.append(
        Regla.segun(
            ruc_valido(ruc),
            "ruc",
            "RUC del emisor válido",
            si=f"{ruc}: dígito verificador correcto.",
            no=f"{ruc or 'Sin RUC'}: inválido.",
            norma=_NORMA_RUC,
        )
    )
    if solicitud.dni and ruc.startswith("10"):
        reglas.append(
            Regla.segun(
                ruc[2:10] == solicitud.dni,
                "rucdni",
                "RUC de persona natural contiene el DNI del solicitante",
                si="Los dígitos 3 a 10 del RUC corresponden al DNI.",
                no="El RUC no corresponde al DNI del solicitante.",
            )
        )
    total, retencion, neto = recibo.monto("total_honorarios"), recibo.monto("retencion"), recibo.monto("neto")
    if total is not None and retencion is not None and neto is not None:
        reglas.append(
            Regla.segun(
                abs(total * RETENCION_CUARTA - retencion) < TOLERANCIA and abs(total - retencion - neto) < TOLERANCIA,
                "cuadre",
                "Retención de 8 % y neto consistentes",
                si=f"{fmt_monto(total)} menos {fmt_monto(retencion)} es {fmt_monto(neto)}.",
                no="Los importes no cuadran con la retención de cuarta categoría.",
                norma="Retención de renta de cuarta categoría",
            )
        )
    emision = recibo.fecha("fecha_emision")
    if emision:
        dias = (hoy - emision).days
        detalle = f"Emitido el {fmt_fecha(emision)} (hace {plural(dias, 'día')})."
        reglas.append(Regla.segun(dias <= ANTIGUEDAD_RECIBO_DIAS, "reciente", f"Recibo de los últimos {ANTIGUEDAD_RECIBO_DIAS} días", si=detalle, no=detalle))
    return reglas
