"""Lenguaje del dominio: etapas, estados, procesos, tipos de documento y parámetros de política."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class Etapa(StrEnum):
    """Etapas del pipeline, en orden."""

    RECEPCION = "recepcion"
    CLASIFICACION = "clasificacion"
    EXTRACCION = "extraccion"
    VALIDACION = "validacion"
    DECISION = "decision"
    REGISTRO = "registro"

    @property
    def nombre(self) -> str:
        return _NOMBRES_ETAPA[self]


_NOMBRES_ETAPA = {
    Etapa.RECEPCION: "Recepción",
    Etapa.CLASIFICACION: "Clasificación",
    Etapa.EXTRACCION: "Extracción",
    Etapa.VALIDACION: "Validación",
    Etapa.DECISION: "Decisión",
    Etapa.REGISTRO: "Registro",
}

# Orígenes de eventos que no son una etapa del pipeline.
REVISION = "revision"
SISTEMA = "sistema"

EstadoEvento = Literal["en_curso", "ok", "alerta", "error", "reintento", "info"]


class Estado(StrEnum):
    """Estados del expediente."""

    RECIBIDO = "recibido"  # en cola
    PROCESANDO = "procesando"
    LISTO = "listo"  # cumple todas las reglas: pasa a evaluación o al área responsable
    OBSERVADO = "observado"  # falta información o un documento no cumple
    EN_REVISION = "en_revision"  # requiere el criterio del analista
    DERIVADO = "derivado"  # reclamo enviado al área especializada
    CERRADO = "cerrado"  # decisión humana registrada
    ERROR = "error"  # el pipeline no pudo terminar


EN_PIPELINE = frozenset({Estado.RECIBIDO, Estado.PROCESANDO})


class Resultado(StrEnum):
    """Resultado del pipeline para un expediente."""

    DIRECTO = "Directo"
    EXCEPCION = "Revisión por excepción"
    OBSERVADO = "Observado al cliente"


# ------------------------------------------------------------------ procesos
@dataclass(frozen=True)
class Proceso:
    """Trámite de Banca de Consumo que atiende el back office."""

    clave: str
    nombre: str
    equipo: str
    sla_horas: int | None  # None: el plazo se cuenta en días hábiles (reclamos)
    minutos_referencia: int  # trabajo manual por expediente; línea base para estimar el tiempo liberado
    documentos: tuple[str, ...]
    descripcion: str


PROCESOS: dict[str, Proceso] = {
    p.clave: p
    for p in (
        Proceso(
            "prestamo_personal",
            "Préstamo personal",
            "Back office créditos",
            48,
            35,
            ("boleta_pago", "recibo_honorarios"),
            "Sustento de ingresos de trabajadores dependientes (boletas) o independientes (recibos por honorarios).",
        ),
        Proceso(
            "compra_deuda",
            "Compra de deuda",
            "Back office créditos",
            96,
            50,
            ("boleta_pago", "recibo_honorarios", "constancia_deuda"),
            "Préstamo para cancelar deudas de consumo de otras entidades.",
        ),
        Proceso(
            "endoso_seguro",
            "Endoso de seguro",
            "Seguros",
            360,
            45,
            ("poliza_seguro",),
            "Reemplazo del seguro de desgravamen por una póliza externa con endoso de cesión de derechos.",
        ),
        Proceso("reclamo", "Reclamo", "Reclamos", None, 40, ("reclamo",), "Carta u hoja de reclamación de un cliente."),
    )
}
SLA_RECLAMO_DIAS_HABILES = 15  # Resolución SBS N.° 04036-2022


# ------------------------------------------------------------------ documentos
TipoCampo = Literal["texto", "fecha", "monto", "porcentaje", "lista", "booleano", "movimientos"]


@dataclass(frozen=True)
class Campo:
    """Dato que se extrae de un documento."""

    clave: str
    etiqueta: str
    tipo: TipoCampo = "texto"
    sensible: bool = False  # se muestra enmascarado y nunca llega al gateway MCP
    ayuda: str = ""  # indicación para el modelo de extracción


@dataclass(frozen=True)
class TipoDocumento:
    """Tipo de documento que reconoce el clasificador."""

    clave: str
    nombre: str
    descripcion: str
    campos: tuple[Campo, ...]

    def campo(self, clave: str) -> Campo | None:
        return next((c for c in self.campos if c.clave == clave), None)

    def etiqueta(self, clave: str) -> str:
        campo = self.campo(clave)
        return campo.etiqueta if campo else clave


_DNI = Campo("dni", "DNI", sensible=True)

TIPOS: dict[str, TipoDocumento] = {
    t.clave: t
    for t in (
        TipoDocumento(
            "boleta_pago",
            "Boleta de pago",
            "Boleta de remuneraciones de un trabajador dependiente (quinta categoría).",
            (
                Campo("empleador", "Empleador"),
                Campo("ruc_empleador", "RUC del empleador"),
                Campo("titular", "Trabajador"),
                _DNI,
                Campo("periodo", "Periodo", ayuda="mes y año de la boleta"),
                Campo("cargo", "Cargo"),
                Campo("fecha_ingreso", "Fecha de ingreso", "fecha"),
                Campo("tipo_contrato", "Tipo de contrato", ayuda="incluye la fecha de vencimiento si es a plazo fijo"),
                Campo("total_ingresos", "Total ingresos", "monto"),
                Campo("total_descuentos", "Total descuentos", "monto"),
                Campo("neto", "Neto a pagar", "monto"),
                Campo("fecha_emision", "Fecha de emisión", "fecha"),
            ),
        ),
        TipoDocumento(
            "recibo_honorarios",
            "Recibo por honorarios",
            "Recibo por honorarios electrónico de un trabajador independiente (cuarta categoría).",
            (
                Campo("titular", "Emisor"),
                Campo("ruc_emisor", "RUC del emisor"),
                Campo("numero_recibo", "N.° de recibo"),
                Campo("fecha_emision", "Fecha de emisión", "fecha"),
                Campo("pagador", "Usuario (pagador)"),
                Campo("ruc_pagador", "RUC del pagador"),
                Campo("concepto", "Concepto"),
                Campo("total_honorarios", "Total honorarios", "monto"),
                Campo("retencion", "Retención", "monto"),
                Campo("neto", "Neto recibido", "monto"),
            ),
        ),
        TipoDocumento(
            "constancia_deuda",
            "Constancia de deuda",
            "Constancia de saldo deudor de otra entidad financiera, usada en compra de deuda.",
            (
                Campo("entidad", "Entidad acreedora"),
                Campo("numero_constancia", "N.° de constancia"),
                Campo("titular", "Titular"),
                _DNI,
                Campo("producto", "Producto"),
                Campo(
                    "numero_producto",
                    "N.° de producto",
                    sensible=True,
                    ayuda="número de tarjeta o cuenta tal como aparece (puede estar enmascarado)",
                ),
                Campo("moneda", "Moneda"),
                Campo("tea", "TEA (%)", "porcentaje", ayuda="tasa efectiva anual en porcentaje, por ejemplo 89.9"),
                Campo("saldo_deudor", "Saldo para cancelación", "monto"),
                Campo("fecha_saldo", "Saldo calculado al", "fecha"),
                Campo("cci_pago", "CCI de pago", sensible=True),
                Campo("vigencia", "Vigencia hasta", "fecha"),
            ),
        ),
        TipoDocumento(
            "poliza_seguro",
            "Póliza con endoso",
            "Póliza de seguro de vida externa con endoso de cesión de derechos, para reemplazar el seguro de desgravamen.",
            (
                Campo("aseguradora", "Aseguradora"),
                Campo("numero_poliza", "N.° de póliza"),
                Campo("titular", "Asegurado"),
                _DNI,
                Campo("moneda", "Moneda"),
                Campo("vigencia_inicio", "Inicio de vigencia", "fecha"),
                Campo("vigencia_fin", "Fin de vigencia", "fecha"),
                Campo("suma_asegurada", "Suma asegurada", "monto"),
                Campo("prima", "Prima mensual", "monto"),
                Campo("ultimo_pago", "Último pago de prima", "fecha"),
                Campo("coberturas", "Coberturas", "lista", ayuda="arreglo con cada cobertura contratada"),
                Campo("beneficiario_endoso", "Endoso a favor de"),
                Campo("credito_asociado", "Crédito asociado", ayuda="número del crédito sobre el que se ceden los derechos"),
                Campo(
                    "firmas_presentes",
                    "Firmas de asegurado y aseguradora",
                    "booleano",
                    ayuda="true solo si se ven la firma del asegurado y la firma o sello de la aseguradora",
                ),
            ),
        ),
        TipoDocumento(
            "reclamo",
            "Reclamo",
            "Carta u hoja de reclamación presentada por un cliente.",
            (
                Campo("titular", "Reclamante"),
                _DNI,
                Campo("fecha_presentacion", "Fecha de presentación", "fecha"),
                Campo("producto", "Producto"),
                Campo("motivo", "Motivo"),
                Campo(
                    "movimientos",
                    "Operaciones reclamadas",
                    "movimientos",
                    ayuda="arreglo de objetos {fecha, comercio, importe} con cada operación reclamada",
                ),
                Campo("monto_reclamado", "Monto reclamado", "monto"),
                Campo("pedido", "Pedido del cliente"),
                Campo("bloqueo_reportado", "Bloqueo de tarjeta reportado", "booleano", ayuda="true si el cliente declara que bloqueó la tarjeta"),
                Campo("contacto", "Contacto", sensible=True, ayuda="correo o teléfono para la respuesta"),
            ),
        ),
    )
}
TIPO_OTRO = "otro"


def nombre_tipo(clave: str | None) -> str:
    tipo = TIPOS.get(clave or "")
    return tipo.nombre if tipo else "Documento no reconocido"


# ------------------------------------------------------------------ parámetros de política
TEA_EVALUACION = 0.22  # tasa con la que se estima la cuota
RATIO_MAXIMO = 0.35  # cuota sobre ingreso neto
INGRESO_MINIMO = 1000.0
UMBRAL_REVISION = 0.90  # confianza bajo la cual un campo pasa a revisión humana
UMBRAL_CLASIFICACION = 0.75  # confianza bajo la cual un documento pasa a clasificación manual

ACCIONES_FINALES: dict[str, str] = {
    "enviar_evaluacion": "Enviado a evaluación crediticia",
    "registrar_endoso": "Endoso registrado",
    "observar_y_notificar": "Observado y notificado al cliente",
    "derivar_especialista": "Derivado a especialista",
    "aprobar_revision": "Aprobado tras revisión",
    "confirmar_derivacion": "Derivación confirmada",
    "reasignar": "Reasignado",
}


def numero_expediente(secuencia: int, anio: int) -> str:
    return f"EXP-{anio}-{secuencia:06d}"
