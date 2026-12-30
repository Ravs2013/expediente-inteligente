"""Plantillas de documentos. Cada una devuelve el PDF y lo que un modelo debería leer en él."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.expedientes.valores import MESES
from reportlab.lib.colors import HexColor

from .lienzo import ALTO, ANCHO, FIRMA, GRIS, SUAVE, TINTA, Lienzo

type Esperado = dict[str, Any]


def _m(valor: float) -> str:
    return f"{valor:,.2f}"


def _f(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _mes(d: date) -> str:
    return f"{MESES[d.month - 1].capitalize()} {d.year}"


def _larga(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def campo(valor: Any, evidencia: str | None, confianza: float = 0.98, pagina: int = 1) -> dict[str, Any]:
    """Campo que un modelo debería extraer del documento."""
    return {"valor": valor, "evidencia": evidencia, "pagina": pagina if valor is not None else None, "confianza": confianza}


def boleta(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Boleta de pago de remuneraciones (quinta categoría)."""
    hoja = Lienzo("Boleta de pago")
    hoja.caja(40, ALTO - 110, ANCHO - 80, 70, SUAVE)
    hoja.texto(54, ALTO - 64, d["empleador"], 13, "Helvetica-Bold")
    hoja.texto(54, ALTO - 80, "RUC ", 9, color=GRIS)
    hoja.texto(76, ALTO - 80, d["ruc"], 9, "Helvetica-Bold")
    hoja.texto(54, ALTO - 94, d["direccion"], 8.5, color=GRIS)
    hoja.texto(ANCHO - 54, ALTO - 64, "BOLETA DE PAGO DE REMUNERACIONES", 10.5, "Helvetica-Bold", derecha=True)
    hoja.texto(ANCHO - 54, ALTO - 80, "D.S. N.° 001-98-TR", 8, color=GRIS, derecha=True)
    periodo = _mes(d["periodo"])
    hoja.texto(ANCHO - 54, ALTO - 96, f"Periodo: {periodo}", 9.5, "Helvetica-Bold", derecha=True)
    y = ALTO - 140
    hoja.par(40, y, "Trabajador", d["trabajador"], 104)
    hoja.par(320, y, "DNI", d["dni"], 86)
    y -= 18
    hoja.par(40, y, "Cargo", d["cargo"], 104)
    hoja.par(320, y, "Fecha de ingreso", _f(d["ingreso"]), 86)
    y -= 18
    hoja.par(40, y, "Régimen pensionario", d["afp"], 104)
    hoja.par(320, y, "Días laborados", "30", 86)
    y -= 18
    contrato = d["contrato"] if not d.get("vence") else f"{d['contrato']} (vence {_f(d['vence'])})"
    hoja.par(40, y, "Tipo de contrato", contrato, 104)
    y -= 34
    col = [40, 220, 397.5, ANCHO - 40]
    hoja.caja(40, y - 4, ANCHO - 80, 18, SUAVE)
    for i, t in enumerate(["INGRESOS", "DESCUENTOS", "APORTES DEL EMPLEADOR"]):
        hoja.texto(col[i] + 8, y + 1, t, 8.5, "Helvetica-Bold")
    aportes = [("EsSalud 9 %", round(d["basico"] * 0.09, 2))]
    filas = max(len(d["ingresos"]), len(d["descuentos"]), len(aportes))
    y0 = y - 4
    for i in range(filas):
        yy = y - 20 - i * 16
        for j, lista in enumerate((d["ingresos"], d["descuentos"], aportes)):
            if i < len(lista):
                hoja.texto(col[j] + 8, yy, lista[i][0], 8.3)
                hoja.texto(col[j + 1] - 8, yy, _m(lista[i][1]), 8.3, derecha=True)
    yb = y - 20 - filas * 16 - 4
    for xx in col:
        hoja.linea(xx, y0, xx, yb)
    hoja.linea(40, yb, ANCHO - 40, yb)
    ti = round(sum(v for _, v in d["ingresos"]), 2)
    td = round(sum(v for _, v in d["descuentos"]), 2)
    neto = d.get("neto_declarado", round(ti - td, 2))
    yt = yb - 16
    hoja.texto(col[0] + 8, yt, "Total ingresos", 8.8, "Helvetica-Bold")
    hoja.texto(col[1] - 8, yt, _m(ti), 8.8, "Helvetica-Bold", derecha=True)
    hoja.texto(col[1] + 8, yt, "Total descuentos", 8.8, "Helvetica-Bold")
    hoja.texto(col[2] - 8, yt, _m(td), 8.8, "Helvetica-Bold", derecha=True)
    hoja.texto(col[2] + 8, yt, "Total aportes", 8.8, "Helvetica-Bold")
    hoja.texto(col[3] - 8, yt, _m(aportes[0][1]), 8.8, "Helvetica-Bold", derecha=True)
    yn = yt - 40
    hoja.caja(ANCHO - 240, yn - 10, 200, 30, SUAVE)
    hoja.texto(ANCHO - 228, yn + 1, "NETO A PAGAR  S/", 10, "Helvetica-Bold")
    hoja.texto(ANCHO - 52, yn + 1, _m(neto), 12, "Helvetica-Bold", derecha=True)
    hoja.texto(40, yn + 1, "Depósito en cuenta sueldo: " + d.get("cuenta", "Cuenta sueldo ****2210"), 8.5, color=GRIS)
    yf = yn - 110
    hoja.firma(150, yf, d.get("firma", "R. Valdivia M."), "Firma del empleador")
    hoja.firma(ANCHO - 150, yf, "", "Firma del trabajador")
    emision = d["emision"]
    hoja.texto(40, yf - 40, f"Fecha de emisión: {_f(emision)}", 8.5, color=GRIS)
    pdf = hoja.cerrar()
    esperado = {
        "tipo": "boleta_pago",
        "confianza_tipo": 0.99,
        "motivo": "Título «Boleta de pago de remuneraciones» y estructura de ingresos y descuentos.",
        "campos": {
            "empleador": campo(d["empleador"], d["empleador"], 0.99),
            "ruc_empleador": campo(d["ruc"], f"RUC {d['ruc']}", 0.99),
            "titular": campo(d["trabajador"], f"Trabajador {d['trabajador']}", 0.99),
            "dni": campo(d["dni"], f"DNI {d['dni']}", 0.99),
            "periodo": campo(periodo, f"Periodo: {periodo}", 0.98),
            "cargo": campo(d["cargo"], f"Cargo {d['cargo']}", 0.97),
            "fecha_ingreso": campo(_f(d["ingreso"]), f"Fecha de ingreso {_f(d['ingreso'])}", 0.97),
            "tipo_contrato": campo(contrato, contrato, 0.96),
            "total_ingresos": campo(ti, f"Total ingresos {_m(ti)}", 0.99),
            "total_descuentos": campo(td, f"Total descuentos {_m(td)}", 0.98),
            "neto": campo(neto, f"NETO A PAGAR S/ {_m(neto)}", 0.99),
            "fecha_emision": campo(_f(emision), f"Fecha de emisión: {_f(emision)}", 0.96),
        },
        "observaciones": d.get("observaciones", []),
    }
    return pdf, esperado


def recibo(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Recibo por honorarios electrónico (cuarta categoría)."""
    hoja = Lienzo("Recibo por honorarios electrónico")
    hoja.caja(40, ALTO - 120, ANCHO - 80, 80)
    hoja.texto(54, ALTO - 66, d["emisor"], 13, "Helvetica-Bold")
    hoja.texto(54, ALTO - 82, d["direccion"], 8.5, color=GRIS)
    hoja.texto(54, ALTO - 96, "Profesión: " + d["profesion"], 8.5, color=GRIS)
    hoja.caja(ANCHO - 230, ALTO - 112, 176, 62, SUAVE)
    hoja.centrado(ANCHO - 142, ALTO - 66, "RUC " + d["ruc"])
    hoja.centrado(ANCHO - 142, ALTO - 82, "RECIBO POR HONORARIOS")
    hoja.centrado(ANCHO - 142, ALTO - 94, "ELECTRÓNICO")
    hoja.centrado(ANCHO - 142, ALTO - 107, "N.° " + d["numero"])
    y = ALTO - 156
    for etiqueta, valor in (
        ("Fecha de emisión", _f(d["fecha"])),
        ("Recibí de", d["usuario"]),
        ("RUC del usuario", d["ruc_usuario"]),
        ("Forma de pago", "Transferencia bancaria"),
    ):
        hoja.par(40, y, etiqueta, valor, 120)
        y -= 18
    y -= 16
    hoja.caja(40, y - 4, ANCHO - 80, 18, SUAVE)
    hoja.texto(48, y + 1, "Concepto", 8.5, "Helvetica-Bold")
    hoja.texto(ANCHO - 48, y + 1, "Importe S/", 8.5, "Helvetica-Bold", derecha=True)
    y -= 22
    total = d["total"]
    ret = round(total * 0.08, 2)
    neto = round(total - ret, 2)
    hoja.texto(48, y, d["concepto"], 9)
    hoja.texto(ANCHO - 48, y, _m(total), 9, derecha=True)
    hoja.linea(40, y - 10, ANCHO - 40, y - 10)
    y -= 34
    for etiqueta, valor, fuerte in (
        ("Total por honorarios", total, False),
        ("Retención (8 %) impuesto a la renta", ret, False),
        ("Total neto recibido", neto, True),
    ):
        hoja.texto(ANCHO - 230, y, etiqueta, 9, "Helvetica-Bold" if fuerte else "Helvetica", TINTA if fuerte else GRIS)
        hoja.texto(ANCHO - 48, y, _m(valor), 9.5, "Helvetica-Bold", derecha=True)
        y -= 18
    hoja.texto(40, y - 60, "Representación impresa del recibo por honorarios electrónico (formato de prueba).", 7.5, color=GRIS)
    pdf = hoja.cerrar()
    esperado = {
        "tipo": "recibo_honorarios",
        "confianza_tipo": 0.98,
        "motivo": "Encabezado «Recibo por honorarios electrónico» con RUC del emisor.",
        "campos": {
            "titular": campo(d["emisor"], d["emisor"], 0.99),
            "ruc_emisor": campo(d["ruc"], f"RUC {d['ruc']}", 0.99),
            "numero_recibo": campo(d["numero"], f"N.° {d['numero']}", 0.98),
            "fecha_emision": campo(_f(d["fecha"]), f"Fecha de emisión {_f(d['fecha'])}", 0.98),
            "pagador": campo(d["usuario"], f"Recibí de {d['usuario']}", 0.97),
            "ruc_pagador": campo(d["ruc_usuario"], f"RUC del usuario {d['ruc_usuario']}", 0.98),
            "concepto": campo(d["concepto"], d["concepto"], 0.96),
            "total_honorarios": campo(total, f"Total por honorarios {_m(total)}", 0.99),
            "retencion": campo(ret, f"Retención (8 %) impuesto a la renta {_m(ret)}", 0.98),
            "neto": campo(neto, f"Total neto recibido {_m(neto)}", 0.99),
        },
        "observaciones": [],
    }
    return pdf, esperado


def constancia(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Constancia de saldo deudor de otra entidad (compra de deuda)."""
    hoja = Lienzo("Constancia de saldo deudor")
    hoja.c.setFillColor(HexColor("#2E3B4E"))
    hoja.c.rect(40, ALTO - 96, ANCHO - 80, 52, stroke=0, fill=1)
    blanco = HexColor("#FFFFFF")
    hoja.texto(56, ALTO - 70, d["entidad"], 15, "Helvetica-Bold", blanco)
    hoja.texto(56, ALTO - 86, "Entidad financiera de prueba", 8, color=HexColor("#D5DBE5"))
    hoja.texto(ANCHO - 56, ALTO - 74, "Lima, " + _larga(d["fecha"]), 9, color=blanco, derecha=True)
    y = ALTO - 140
    hoja.texto(40, y, "CONSTANCIA DE SALDO DEUDOR PARA CANCELACIÓN", 12.5, "Helvetica-Bold")
    y -= 16
    hoja.texto(40, y, f"N.° de constancia: {d['numero']}", 9, color=GRIS)
    y -= 30
    for linea in (
        "Por medio de la presente dejamos constancia de que el(la) cliente identificado(a) a continuación",
        "mantiene la siguiente obligación con nuestra entidad, cuyo saldo total para cancelación se detalla:",
    ):
        hoja.texto(40, y, linea, 9.5)
        y -= 14
    y -= 14
    hoja.caja(40, y - 118, ANCHO - 80, 132)
    yy = y - 6
    saldo = d["saldo"]
    for etiqueta, valor in (
        ("Titular", d["titular"]),
        ("Documento de identidad", "DNI " + d["dni"]),
        ("Producto", d["producto"]),
        ("Número de producto", d["numero_producto"]),
        ("Moneda", "Soles (PEN)"),
        ("Tasa efectiva anual (TEA)", f"{d['tea']:.2f} %"),
        ("Saldo total para cancelación", f"S/ {_m(saldo)}"),
        ("Saldo calculado al", _f(d["fecha"])),
    ):
        hoja.par(56, yy, etiqueta, valor, 170, 9.5)
        yy -= 16
    y = yy - 36
    hoja.par(40, y, "Cuenta de la entidad para el pago (CCI)", d["cci"], 210)
    y -= 18
    hoja.par(40, y, "Vigencia de la constancia hasta", _f(d["vigencia"]), 210)
    y -= 36
    for linea in (
        "El saldo incluye capital, intereses compensatorios, comisiones y seguros a la fecha indicada.",
        "Para la cancelación por compra de deuda, el abono debe realizarse a la cuenta indicada antes del",
        "vencimiento de la vigencia.",
    ):
        hoja.texto(40, y, linea, 8.5, color=GRIS)
        y -= 13
    hoja.firma(ANCHO - 150, y - 50, d.get("firmante", "hoja. Cárdenas R."), "Área de Atención al Cliente")
    pdf = hoja.cerrar()
    esperado = {
        "tipo": "constancia_deuda",
        "confianza_tipo": 0.99,
        "motivo": "Título «Constancia de saldo deudor para cancelación» de otra entidad.",
        "campos": {
            "entidad": campo(d["entidad"], d["entidad"], 0.99),
            "numero_constancia": campo(d["numero"], f"N.° de constancia: {d['numero']}", 0.98),
            "titular": campo(d["titular"], f"Titular {d['titular']}", 0.99),
            "dni": campo(d["dni"], f"DNI {d['dni']}", 0.99),
            "producto": campo(d["producto"], d["producto"], 0.97),
            "numero_producto": campo(d["numero_producto"], d["numero_producto"], 0.95),
            "moneda": campo("PEN", "Soles (PEN)", 0.99),
            "tea": campo(d["tea"], f"Tasa efectiva anual (TEA) {d['tea']:.2f} %", 0.98),
            "saldo_deudor": campo(saldo, f"Saldo total para cancelación S/ {_m(saldo)}", 0.99),
            "fecha_saldo": campo(_f(d["fecha"]), f"Saldo calculado al {_f(d['fecha'])}", 0.98),
            "cci_pago": campo(d["cci"], d["cci"], 0.96),
            "vigencia": campo(_f(d["vigencia"]), f"Vigencia de la constancia hasta {_f(d['vigencia'])}", 0.98),
        },
        "observaciones": [],
    }
    return pdf, esperado


CONDICIONES = [
    "Artículo 1. Objeto del seguro. La compañía cubre los riesgos de fallecimiento e invalidez descritos en las condiciones particulares,",
    "siempre que ocurran durante la vigencia de la póliza y no se encuentren excluidos de manera expresa en estas condiciones generales.",
    "Artículo 2. Vigencia. La póliza se renueva de forma automática en cada aniversario salvo comunicación en contrario de cualquiera de",
    "las partes con treinta días de anticipación. La falta de pago de la prima suspende la cobertura según el artículo 5.",
    "Artículo 3. Beneficiarios. El asegurado puede designar o modificar beneficiarios por escrito. El endoso de cesión de derechos",
    "prevalece sobre la designación de beneficiarios hasta por el saldo insoluto de la obligación cedida.",
    "Artículo 4. Declaración de salud. Las declaraciones inexactas o reticentes, hechas de mala fe, producen la nulidad del contrato.",
    "Artículo 5. Pago de primas. La prima se paga por adelantado en la frecuencia pactada. Existe un plazo de gracia de treinta días.",
    "Artículo 6. Exclusiones. No se cubren los siniestros causados por actos dolosos del asegurado ni los ocurridos durante la",
    "participación en actividades ilícitas. Otras exclusiones constan en el anexo de exclusiones de esta póliza.",
    "Artículo 7. Aviso de siniestro. El beneficiario debe comunicar el siniestro a la compañía dentro de los plazos legales.",
    "Artículo 8. Solución de controversias. Las partes pueden acudir a la Defensoría del Asegurado o a la vía judicial.",
]


def poliza(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Póliza de seguro de vida con endoso de cesión de derechos; ``paginas_condiciones`` agrega páginas."""
    extra = d.get("paginas_condiciones", 0)
    total = 1 + extra
    hoja = Lienzo("Póliza de seguro de vida")
    verde = HexColor("#24493F")
    hoja.linea(40, ALTO - 50, ANCHO - 40, ALTO - 50, HexColor("#2E5E52"), 3)
    hoja.texto(40, ALTO - 74, d["aseguradora"], 14, "Helvetica-Bold")
    hoja.texto(40, ALTO - 88, "Compañía de seguros de prueba", 8, color=GRIS)
    hoja.texto(ANCHO - 40, ALTO - 74, "PÓLIZA DE SEGURO DE VIDA INDIVIDUAL", 10.5, "Helvetica-Bold", derecha=True)
    hoja.texto(ANCHO - 40, ALTO - 88, "Condiciones particulares", 8.5, color=GRIS, derecha=True)
    y = ALTO - 126
    hoja.caja(40, y - 112, ANCHO - 80, 126, SUAVE)
    yy = y - 4
    suma, prima = d["suma"], d["prima"]
    for (e1, v1), (e2, v2) in (
        (("N.° de póliza", d["numero"]), ("Moneda", "Soles")),
        (("Asegurado", d["asegurado"]), ("DNI", d["dni"])),
        (("Fecha de nacimiento", d["nacimiento"]), ("Frecuencia de pago", "Mensual")),
        (("Inicio de vigencia", _f(d["inicio"])), ("Fin de vigencia", _f(d["fin"]))),
        (("Suma asegurada", f"S/ {_m(suma)}"), ("Prima mensual", f"S/ {_m(prima)}")),
        (("Último pago registrado", _f(d["ultimo_pago"])), ("Canal", "Corredor de seguros")),
    ):
        hoja.par(52, yy, e1, v1, 110)
        hoja.par(320, yy, e2, v2, 100)
        yy -= 18
    y -= 140
    hoja.texto(40, y, "COBERTURAS CONTRATADAS", 10, "Helvetica-Bold")
    y -= 8
    hoja.linea(40, y, ANCHO - 40, y)
    y -= 16
    for cob in d["coberturas"]:
        hoja.texto(48, y, cob, 9)
        hoja.texto(ANCHO - 48, y, "100 % de la suma asegurada", 9, derecha=True)
        y -= 15
    y -= 24
    hoja.caja(40, y - 104, ANCHO - 80, 118, None, HexColor("#2E5E52"))
    hoja.texto(52, y - 6, "ENDOSO DE CESIÓN DE DERECHOS INDEMNIZATORIOS", 10, "Helvetica-Bold", verde)
    yy = y - 26
    for linea in (
        "El asegurado cede, en forma irrevocable y hasta la cancelación total de la obligación,",
        "los derechos indemnizatorios de la presente póliza hasta por el saldo insoluto del crédito.",
        "La aseguradora se obliga a comunicar al beneficiario cualquier falta de pago o anulación.",
    ):
        hoja.texto(52, yy, linea, 8.8)
        yy -= 13
    credito = f"Crédito vehicular N.° {d['credito']}"
    hoja.par(52, yy - 6, "A favor de", "Entidad acreedora del crédito indicado", 80)
    hoja.par(52, yy - 22, "Crédito asociado", credito, 80)
    y -= 150
    if d.get("firmas", True):
        hoja.firma(150, y, d["firma_asegurado"], "Firma del asegurado")
        hoja.firma(ANCHO - 150, y, "Aseguradora Horizonte", "Firma y sello de la aseguradora")
    else:
        hoja.firma(150, y, "", "Firma del asegurado")
        hoja.firma(ANCHO - 150, y, "", "Firma y sello de la aseguradora")
    hoja.texto(40, y - 40, f"Emitida en Lima, {_larga(d['inicio'])}", 8.5, color=GRIS)
    for p in range(2, total + 1):
        hoja.nueva_pagina(p - 1, total)
        hoja.texto(40, ALTO - 60, "CONDICIONES GENERALES DEL SEGURO DE VIDA INDIVIDUAL", 11, "Helvetica-Bold")
        hoja.texto(40, ALTO - 74, f"Póliza N.° {d['numero']}, anexo {p - 1}", 8.5, color=GRIS)
        yy = ALTO - 104
        for _ in range(3):
            for linea in CONDICIONES:
                hoja.texto(40, yy, linea, 7.6)
                yy -= 12
            yy -= 8
    pdf = hoja.cerrar(total, total) if total > 1 else hoja.cerrar()
    conf_firmas = d.get("confianza_firmas", 0.97)
    esperado = {
        "tipo": "poliza_seguro",
        "confianza_tipo": 0.98,
        "motivo": "Póliza de seguro de vida con endoso de cesión de derechos.",
        "campos": {
            "aseguradora": campo(d["aseguradora"], d["aseguradora"], 0.99),
            "numero_poliza": campo(d["numero"], f"N.° de póliza {d['numero']}", 0.98),
            "titular": campo(d["asegurado"], f"Asegurado {d['asegurado']}", 0.99),
            "dni": campo(d["dni"], f"DNI {d['dni']}", 0.99),
            "moneda": campo("PEN", "Moneda Soles", 0.97),
            "vigencia_inicio": campo(_f(d["inicio"]), f"Inicio de vigencia {_f(d['inicio'])}", 0.98),
            "vigencia_fin": campo(_f(d["fin"]), f"Fin de vigencia {_f(d['fin'])}", 0.98),
            "suma_asegurada": campo(suma, f"Suma asegurada S/ {_m(suma)}", 0.99),
            "prima": campo(prima, f"Prima mensual S/ {_m(prima)}", 0.97),
            "ultimo_pago": campo(_f(d["ultimo_pago"]), f"Último pago registrado {_f(d['ultimo_pago'])}", 0.96),
            "coberturas": campo(d["coberturas"], d["coberturas"][0], 0.96),
            "beneficiario_endoso": campo("Entidad acreedora del crédito indicado", "A favor de Entidad acreedora del crédito indicado", 0.93),
            "credito_asociado": campo(d["credito"], credito, 0.97),
            "firmas_presentes": campo(bool(d.get("firmas", True)), "Firma y sello de la aseguradora", conf_firmas),
        },
        "observaciones": d.get("observaciones", []),
    }
    return pdf, esperado


def reclamo(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Carta de reclamo por cargos no reconocidos."""
    hoja = Lienzo("Carta de reclamo")
    fecha = "Lima, " + _larga(d["fecha"])
    hoja.texto(ANCHO - 40, ALTO - 70, fecha, 9.5, derecha=True)
    y = ALTO - 106
    for linea in ("Señores", "Área de Atención de Reclamos", "Presente.-"):
        hoja.texto(40, y, linea, 9.5, "Helvetica-Bold" if linea.startswith("Área") else "Helvetica")
        y -= 14
    y -= 14
    hoja.texto(40, y, "Asunto: Reclamo por cargos no reconocidos en tarjeta de crédito", 9.5, "Helvetica-Bold")
    y -= 26
    hoja.texto(40, y, f"Yo, {d['nombre']}, identificado(a) con DNI {d['dni']}, titular de la tarjeta de crédito", 9.5)
    y -= 14
    hoja.texto(40, y, f"terminada en {d['tarjeta']}, presento el siguiente reclamo:", 9.5)
    y -= 26
    for linea in d["cuerpo"]:
        hoja.texto(40, y, linea, 9.5)
        y -= 14
    y -= 10
    hoja.caja(40, y - 52, ANCHO - 80, 64, SUAVE)
    hoja.texto(52, y - 2, "Fecha", 8.5, "Helvetica-Bold")
    hoja.texto(130, y - 2, "Comercio", 8.5, "Helvetica-Bold")
    hoja.texto(ANCHO - 52, y - 2, "Importe S/", 8.5, "Helvetica-Bold", derecha=True)
    yy = y - 18
    for f, comercio, importe in d["movimientos"]:
        hoja.texto(52, yy, _f(f), 9)
        hoja.texto(130, yy, comercio, 9)
        hoja.texto(ANCHO - 52, yy, _m(importe), 9, "Helvetica-Bold", derecha=True)
        yy -= 15
    total = round(sum(m[2] for m in d["movimientos"]), 2)
    hoja.texto(ANCHO - 140, yy - 2, "Total:", 9, "Helvetica-Bold")
    hoja.texto(ANCHO - 52, yy - 2, _m(total), 9.5, "Helvetica-Bold", derecha=True)
    y = yy - 34
    pedido = d["pedido"]
    for linea in pedido:
        hoja.texto(40, y, linea, 9.5)
        y -= 14
    y -= 10
    for linea in ("Agradeceré una respuesta por correo electrónico dentro del plazo de ley.", "Atentamente,"):
        hoja.texto(40, y, linea, 9.5)
        y -= 14
    y -= 46
    hoja.c.setFont("Helvetica-Oblique", 12)
    hoja.c.setFillColor(FIRMA)
    hoja.c.drawString(60, y + 8, d["firma"])
    hoja.linea(40, y, 220, y, TINTA)
    hoja.texto(40, y - 13, d["nombre"], 8.5)
    contacto = f"Correo: {d['correo']}   Celular: {d['celular']}"
    hoja.texto(40, y - 26, contacto, 8.5, color=GRIS)
    pdf = hoja.cerrar()
    esperado = {
        "tipo": "reclamo",
        "confianza_tipo": 0.99,
        "motivo": "Carta dirigida al área de reclamos con asunto de cargos no reconocidos.",
        "campos": {
            "titular": campo(d["nombre"], f"Yo, {d['nombre']}", 0.99),
            "dni": campo(d["dni"], f"DNI {d['dni']}", 0.99),
            "fecha_presentacion": campo(_f(d["fecha"]), fecha, 0.97),
            "producto": campo(f"Tarjeta de crédito terminada en {d['tarjeta']}", f"terminada en {d['tarjeta']}", 0.98),
            "motivo": campo("Cargos no reconocidos por compras por internet", "Reclamo por cargos no reconocidos en tarjeta de crédito", 0.96),
            "movimientos": campo(
                [{"fecha": _f(f), "comercio": com, "importe": imp} for f, com, imp in d["movimientos"]],
                " ".join(f"{_f(f)} {com} {_m(imp)}" for f, com, imp in d["movimientos"])[:120],
                0.97,
            ),
            "monto_reclamado": campo(total, f"Total: {_m(total)}", 0.99),
            "pedido": campo(" ".join(pedido), pedido[0][:110], 0.95),
            "bloqueo_reportado": campo(d.get("bloqueo", True), "Bloqueé la tarjeta el mismo día por la banca móvil" if d.get("bloqueo", True) else None, 0.94),
            "contacto": campo(f"{d['correo']} {d['celular']}", contacto, 0.97),
        },
        "observaciones": [],
    }
    return pdf, esperado


def declaracion_domicilio(d: dict[str, Any]) -> tuple[bytes, Esperado]:
    """Documento que no corresponde a ningún tipo reconocido (declaración jurada de domicilio)."""
    hoja = Lienzo("Declaración jurada de domicilio")
    hoja.centrado(ANCHO / 2, ALTO - 90, "DECLARACIÓN JURADA DE DOMICILIO", 14)
    y = ALTO - 140
    for linea in (
        f"Yo, {d['nombre']}, identificado(a) con DNI {d['dni']}, declaro bajo juramento que mi domicilio",
        f"actual y habitual se encuentra en {d['direccion']}.",
        "",
        "Formulo la presente declaración en virtud del principio de presunción de veracidad, y me someto a las",
        "responsabilidades administrativas, civiles y penales en caso de falsedad.",
    ):
        hoja.texto(60, y, linea, 10)
        y -= 18
    hoja.texto(60, y - 20, "Lima, " + _larga(d["fecha"]), 10)
    hoja.firma(ANCHO / 2, y - 120, d["firma"], "Firma del declarante")
    return hoja.cerrar(), {"tipo": "otro", "confianza_tipo": 0.12, "motivo": "Declaración jurada de domicilio: no es un documento del proceso."}
