"""Expedientes de prueba: cada caso recorre un camino distinto del pipeline, con fechas relativas a un día dado."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.expedientes.dominio import Estado
from app.expedientes.valores import MESES, sumar_meses

from . import archivos, plantillas


@dataclass
class Documento:
    nombre: str
    pdf: bytes
    esperado: dict[str, Any] | None = None


@dataclass
class Caso:
    clave: str
    descripcion: str
    estado: Estado
    proceso: str
    canal: str
    solicitud: dict[str, Any]
    cliente: str
    dni: str
    documentos: list[Documento]
    region: str = "Lima"


def _boleta_quispe(hoy: date, meses_atras: int, **extra: Any) -> dict[str, Any]:
    periodo = date(hoy.year, hoy.month, 1)
    periodo = sumar_meses(periodo, -meses_atras)
    fin_mes = sumar_meses(periodo, 1) - timedelta(days=1)
    return {
        "empleador": "Industrias Alimentarias del Sur S.A.C.",
        "ruc": "20601234573",
        "direccion": "Av. Los Frutales 1180, Ate, Lima",
        "periodo": periodo,
        "trabajador": "María Fernanda Quispe Rojas",
        "dni": "46218739",
        "cargo": "Supervisora de Calidad",
        "ingreso": date(2021, 3, 3),
        "afp": "AFP Prima",
        "contrato": "Plazo indeterminado",
        "basico": 4800.0,
        "ingresos": [("Remuneración básica", 4800.0), ("Asignación familiar", 113.0), ("Horas extras 25 %", 350.0 if meses_atras == 1 else 280.0)],
        "descuentos": [
            ("Aporte obligatorio AFP 10 %", 526.30 if meses_atras == 1 else 519.30),
            ("Prima de seguro AFP", 72.10),
            ("Renta de 5.ª categoría", 214.50),
        ],
        "emision": fin_mes,
        **extra,
    }


def _caso_compra_deuda(hoy: date) -> dict[str, Any]:
    b1, e1 = plantillas.boleta(_boleta_quispe(hoy, 1))
    b2, e2 = plantillas.boleta(_boleta_quispe(hoy, 2))
    k, ek = plantillas.constancia(
        {
            "entidad": "Banco Andino del Pacífico",
            "fecha": hoy - timedelta(days=2),
            "numero": "CSD-2026-0458127",
            "titular": "María Fernanda Quispe Rojas",
            "dni": "46218739",
            "producto": "Tarjeta de crédito Visa Clásica",
            "numero_producto": "4557 **** **** 8812",
            "tea": 89.9,
            "saldo": 18450.30,
            "cci": "003-120-004587219633-45",
            "vigencia": hoy + timedelta(days=25),
        }
    )
    return {
        "proceso": "compra_deuda",
        "canal": "Banca Móvil",
        "cliente": "María Fernanda Quispe Rojas",
        "dni": "46218739",
        "solicitud": {"monto": 18500, "plazo_meses": 36},
        "documentos": [
            Documento("boleta-mes-1-quispe.pdf", b1, e1),
            Documento("boleta-mes-2-quispe.pdf", b2, e2),
            Documento("constancia-deuda-banco-andino.pdf", k, ek),
        ],
    }


def _caso_boleta_antigua(hoy: date) -> dict[str, Any]:
    periodo = sumar_meses(date(hoy.year, hoy.month, 1), -5)
    d = {
        "empleador": "Servicios Logísticos Pacífico S.A.",
        "ruc": "20512398767",
        "direccion": "Jr. Huáscar 455, Callao",
        "periodo": periodo,
        "trabajador": "Luis Alberto Ramos Huamán",
        "dni": "43870126",
        "cargo": "Asistente de Almacén",
        "ingreso": date(2023, 8, 15),
        "afp": "ONP",
        "contrato": "Plazo fijo",
        "vence": sumar_meses(hoy, 2),
        "basico": 3000.0,
        "ingresos": [("Remuneración básica", 3000.0), ("Bonificación por producción", 200.0)],
        "descuentos": [("Aporte ONP 13 %", 416.0)],
        "emision": sumar_meses(periodo, 1) - timedelta(days=1),
        "firma": "P. Gutiérrez",
    }
    b, e = plantillas.boleta(d)
    return {
        "proceso": "prestamo_personal",
        "canal": "Agencia Callao",
        "cliente": "Luis Alberto Ramos Huamán",
        "dni": "43870126",
        "solicitud": {"monto": 12000, "plazo_meses": 24},
        "documentos": [Documento("boleta-ramos.pdf", b, e)],
        "region": "Callao",
    }


def _caso_independiente(hoy: date) -> dict[str, Any]:
    r, e = plantillas.recibo(
        {
            "emisor": "Jorge Luis Paredes Salazar",
            "ruc": "10452378910",
            "direccion": "Calle Las Camelias 732, San Isidro, Lima",
            "profesion": "Ingeniero de Sistemas",
            "numero": "E001-245",
            "fecha": hoy - timedelta(days=9),
            "usuario": "Consultora Estratégica Lima S.A.C.",
            "ruc_usuario": "20554781234",
            "concepto": f"Servicios de consultoría en analítica de datos - {MESES[(hoy - timedelta(days=9)).month - 1]} {(hoy - timedelta(days=9)).year}",
            "total": 6500.0,
        }
    )
    return {
        "proceso": "prestamo_personal",
        "canal": "Banca por Internet",
        "cliente": "Jorge Luis Paredes Salazar",
        "dni": "45237891",
        "solicitud": {"monto": 25000, "plazo_meses": 48},
        "documentos": [Documento("recibo-honorarios-paredes.pdf", r, e)],
    }


def _poliza_medina(hoy: date, **extra: Any) -> dict[str, Any]:
    inicio = hoy - timedelta(days=12)
    return {
        "aseguradora": "Aseguradora Horizonte S.A.",
        "numero": "VH-2026-0048813",
        "asegurado": "Carlos Eduardo Medina Torres",
        "dni": "41758236",
        "nacimiento": "14/05/1983",
        "inicio": inicio,
        "fin": sumar_meses(inicio, 60),
        "suma": 85000.0,
        "prima": 64.5,
        "ultimo_pago": hoy - timedelta(days=5),
        "coberturas": ["Muerte natural", "Muerte accidental", "Invalidez total y permanente por accidente o enfermedad"],
        "credito": "191-48812763",
        "firma_asegurado": "C. Medina T.",
        "confianza_firmas": 0.86,
        **extra,
    }


def _caso_endoso_observado(hoy: date) -> dict[str, Any]:
    p, e = plantillas.poliza(_poliza_medina(hoy))
    return {
        "proceso": "endoso_seguro",
        "canal": "Agencia San Isidro",
        "cliente": "Carlos Eduardo Medina Torres",
        "dni": "41758236",
        "solicitud": {"credito": "191-48812763", "saldo_credito": 92400, "plazo_restante_meses": 54},
        "documentos": [Documento("poliza-vida-endoso-medina.pdf", p, e)],
    }


def _caso_endoso_aprobado(hoy: date) -> dict[str, Any]:
    p, e = plantillas.poliza(
        _poliza_medina(
            hoy,
            asegurado="Gabriela Inés Soto Luna",
            dni="40317725",
            numero="VH-2026-0051290",
            suma=120000.0,
            credito="191-50127734",
            firma_asegurado="G. Soto L.",
            confianza_firmas=0.97,
            paginas_condiciones=4,
        )
    )
    return {
        "proceso": "endoso_seguro",
        "canal": "Correo electrónico",
        "cliente": "Gabriela Inés Soto Luna",
        "dni": "40317725",
        "solicitud": {"credito": "191-50127734", "saldo_credito": 98750, "plazo_restante_meses": 48},
        "documentos": [Documento("poliza-endoso-soto-5-paginas.pdf", p, e)],
        "region": "Arequipa",
    }


def _caso_reclamo(hoy: date) -> dict[str, Any]:
    presentado = hoy - timedelta(days=4)
    compra = presentado - timedelta(days=12)
    r, e = plantillas.reclamo(
        {
            "fecha": presentado,
            "nombre": "Ana Lucía Torres Vega",
            "dni": "72459183",
            "tarjeta": "4471",
            "cuerpo": [
                f"El día {compra.day + 1 if compra.day < 28 else compra.day} revisé mi estado de cuenta en la banca móvil y encontré dos cargos por",
                "compras por internet que no realicé ni autoricé. En esas fechas tenía la tarjeta física conmigo",
                "y no recibí ningún mensaje de verificación. Bloqueé la tarjeta el mismo día por la banca móvil.",
            ],
            "movimientos": [(compra, "TIENDA DIGITAL GLOBAL", 1249.90), (compra, "TIENDA DIGITAL GLOBAL", 389.00)],
            "pedido": [
                "Solicito el extorno de ambos cargos, la anulación de los intereses generados y la emisión",
                "de una nueva tarjeta. Adjunto la constancia de bloqueo emitida por la banca móvil.",
            ],
            "firma": "Ana L. Torres",
            "correo": "ana.torres@example.com",
            "celular": "999 000 111",
        }
    )
    return {
        "proceso": "reclamo",
        "canal": "Agencia Miraflores",
        "cliente": "Ana Lucía Torres Vega",
        "dni": "72459183",
        "solicitud": {"tarjeta": "4471"},
        "documentos": [Documento("reclamo-cargos-no-reconocidos.pdf", r, e)],
    }


def _caso_alterada(hoy: date) -> dict[str, Any]:
    d = _boleta_quispe(
        hoy,
        1,
        trabajador="Diego Martín Flores Cano",
        dni="44120983",
        empleador="Comercializadora Norte Andino S.A.C.",
        ruc="20481235678",
        cargo="Jefe de Ventas",
    )
    d["ingresos"] = [("Remuneración básica", 3900.0), ("Comisiones", 620.0)]
    d["descuentos"] = [("Aporte obligatorio AFP 10 %", 452.0), ("Prima de seguro AFP", 61.0), ("Renta de 5.ª categoría", 138.0)]
    d["neto_declarado"] = 5869.0  # 4,520.00 - 651.00 = 3,869.00: el neto fue alterado
    d["observaciones"] = ["El neto a pagar no coincide con la diferencia entre ingresos y descuentos."]
    b, e = plantillas.boleta(d)
    d2 = _boleta_quispe(
        hoy,
        2,
        trabajador="Diego Martín Flores Cano",
        dni="44120983",
        empleador="Comercializadora Norte Andino S.A.C.",
        ruc="20481235678",
        cargo="Jefe de Ventas",
    )
    d2["ingresos"] = [("Remuneración básica", 3900.0), ("Comisiones", 540.0)]
    d2["descuentos"] = [("Aporte obligatorio AFP 10 %", 444.0), ("Prima de seguro AFP", 61.0), ("Renta de 5.ª categoría", 131.0)]
    b2, e2 = plantillas.boleta(d2)
    return {
        "proceso": "prestamo_personal",
        "canal": "Agencia Trujillo",
        "cliente": "Diego Martín Flores Cano",
        "dni": "44120983",
        "solicitud": {"monto": 30000, "plazo_meses": 36},
        "documentos": [Documento("boleta-flores-mes-1.pdf", b, e), Documento("boleta-flores-mes-2.pdf", b2, e2)],
        "region": "La Libertad",
    }


def _caso_escaneado(hoy: date) -> dict[str, Any]:
    d = _boleta_quispe(
        hoy, 1, trabajador="Rosa Elena Chávez Díaz", dni="47791204", empleador="Clínica San Gabriel S.A.C.", ruc="20605412344", cargo="Enfermera Especialista"
    )
    b, e = plantillas.boleta(d)
    d2 = _boleta_quispe(
        hoy, 2, trabajador="Rosa Elena Chávez Díaz", dni="47791204", empleador="Clínica San Gabriel S.A.C.", ruc="20605412344", cargo="Enfermera Especialista"
    )
    b2, e2 = plantillas.boleta(d2)
    for esperado in (e, e2):
        for campo in esperado["campos"].values():
            campo["confianza"] = round(min(campo["confianza"], 0.95) - 0.02, 2)
    e["campos"]["total_descuentos"]["confianza"] = 0.84  # dígitos borrosos en el escaneo
    return {
        "proceso": "prestamo_personal",
        "canal": "Agencia Arequipa",
        "cliente": "Rosa Elena Chávez Díaz",
        "dni": "47791204",
        "solicitud": {"monto": 15000, "plazo_meses": 24},
        "documentos": [
            Documento("boleta-escaneada-chavez.pdf", archivos.escanear(b, semilla=11), e),
            Documento("boleta-escaneada-chavez-2.pdf", archivos.escanear(b2, semilla=12), e2),
        ],
        "region": "Arequipa",
    }


def _caso_no_reconocido(hoy: date) -> dict[str, Any]:
    b1, e1 = plantillas.boleta(
        _boleta_quispe(
            hoy,
            1,
            trabajador="Marco Antonio Salas Ruiz",
            dni="42093317",
            empleador="Constructora Valle Verde S.A.",
            ruc="20100047218",
            cargo="Ingeniero Residente",
        )
    )
    b2, e2 = plantillas.boleta(
        _boleta_quispe(
            hoy,
            2,
            trabajador="Marco Antonio Salas Ruiz",
            dni="42093317",
            empleador="Constructora Valle Verde S.A.",
            ruc="20100047218",
            cargo="Ingeniero Residente",
        )
    )
    o, eo = plantillas.declaracion_domicilio(
        {
            "nombre": "Marco Antonio Salas Ruiz",
            "dni": "42093317",
            "direccion": "Jr. Los Pinos 218, Santiago de Surco, Lima",
            "fecha": hoy - timedelta(days=3),
            "firma": "M. Salas R.",
        }
    )
    return {
        "proceso": "prestamo_personal",
        "canal": "Banca Móvil",
        "cliente": "Marco Antonio Salas Ruiz",
        "dni": "42093317",
        "solicitud": {"monto": 20000, "plazo_meses": 36},
        "documentos": [Documento("boleta-salas-1.pdf", b1, e1), Documento("boleta-salas-2.pdf", b2, e2), Documento("documento-adicional.pdf", o, eo)],
    }


def _caso_archivos_con_problemas(hoy: date) -> dict[str, Any]:
    d = _boleta_quispe(
        hoy, 1, trabajador="Pedro Pablo Núñez Rivas", dni="45560921", empleador="Agroexportadora Pampa Sur S.A.C.", ruc="20530011233", cargo="Analista Contable"
    )
    b, _ = plantillas.boleta(d)
    b2, _ = plantillas.boleta(
        _boleta_quispe(
            hoy,
            2,
            trabajador="Pedro Pablo Núñez Rivas",
            dni="45560921",
            empleador="Agroexportadora Pampa Sur S.A.C.",
            ruc="20530011233",
            cargo="Analista Contable",
        )
    )
    return {
        "proceso": "prestamo_personal",
        "canal": "Banca por Internet",
        "cliente": "Pedro Pablo Núñez Rivas",
        "dni": "45560921",
        "solicitud": {"monto": 9000, "plazo_meses": 18},
        "documentos": [Documento("boleta-con-contrasena.pdf", archivos.proteger(b)), Documento("boleta-descarga-incompleta.pdf", archivos.danar(b2))],
        "region": "Piura",
    }


def _caso_titular_distinto(hoy: date) -> dict[str, Any]:
    b1, e1 = plantillas.boleta(
        _boleta_quispe(
            hoy,
            1,
            trabajador="Patricia Elena Vargas Ríos",
            dni="41207765",
            empleador="Laboratorios Unión S.A.",
            ruc="20100160227",
            cargo="Química Farmacéutica",
        )
    )
    b2, e2 = plantillas.boleta(
        _boleta_quispe(
            hoy,
            2,
            trabajador="Patricia Elena Vargas Ríos",
            dni="41207765",
            empleador="Laboratorios Unión S.A.",
            ruc="20100160227",
            cargo="Química Farmacéutica",
        )
    )
    k, ek = plantillas.constancia(
        {
            "entidad": "Financiera Crece Perú",
            "fecha": hoy - timedelta(days=1),
            "numero": "FCP-77120-26",
            "titular": "Patricia Rosa Vargas Rojas",
            "dni": "41207790",
            "producto": "Préstamo personal",
            "numero_producto": "PP-0091-22817",
            "tea": 54.5,
            "saldo": 22100.0,
            "cci": "035-001-000912281700-11",
            "vigencia": hoy + timedelta(days=20),
        }
    )
    return {
        "proceso": "compra_deuda",
        "canal": "Televentas",
        "cliente": "Patricia Elena Vargas Ríos",
        "dni": "41207765",
        "solicitud": {"monto": 22500, "plazo_meses": 48},
        "documentos": [Documento("boleta-vargas-1.pdf", b1, e1), Documento("boleta-vargas-2.pdf", b2, e2), Documento("constancia-financiera.pdf", k, ek)],
        "region": "Lambayeque",
    }


_CASOS: dict[str, tuple[str, Estado, Callable[[date], dict[str, Any]]]] = {
    "compra-deuda-completa": ("Dos boletas y una constancia vigente: cumple todas las reglas.", Estado.LISTO, _caso_compra_deuda),
    "endoso-equivalente": ("Póliza de 5 páginas con coberturas, suma y firmas correctas.", Estado.LISTO, _caso_endoso_aprobado),
    "reclamo-cargos": ("Reclamo por cargos no reconocidos, con plazo legal de 15 días hábiles.", Estado.DERIVADO, _caso_reclamo),
    "boleta-antigua": ("Una boleta de hace 5 meses y un contrato a plazo fijo.", Estado.OBSERVADO, _caso_boleta_antigua),
    "independiente-un-recibo": ("Un recibo por honorarios; la política pide tres.", Estado.OBSERVADO, _caso_independiente),
    "endoso-suma-insuficiente": ("La suma asegurada no cubre el saldo del crédito.", Estado.OBSERVADO, _caso_endoso_observado),
    "boleta-alterada": ("El neto no coincide con ingresos menos descuentos.", Estado.OBSERVADO, _caso_alterada),
    "titular-distinto": ("La constancia de deuda es de otra persona.", Estado.OBSERVADO, _caso_titular_distinto),
    "boletas-escaneadas": ("Escaneos sin capa de texto, con un campo borroso.", Estado.EN_REVISION, _caso_escaneado),
    "documento-no-reconocido": ("Incluye una declaración jurada de domicilio.", Estado.EN_REVISION, _caso_no_reconocido),
    "archivos-no-procesables": ("Un PDF con contraseña y otro incompleto.", Estado.OBSERVADO, _caso_archivos_con_problemas),
}
CLAVES = tuple(_CASOS)


def crear_caso(clave: str, hoy: date) -> Caso:
    """Genera los documentos de un caso con fechas relativas a ``hoy``."""
    descripcion, estado, crear = _CASOS[clave]
    return Caso(clave=clave, descripcion=descripcion, estado=estado, **crear(hoy))
