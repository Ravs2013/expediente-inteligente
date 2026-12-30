"""Evaluación de todas las reglas de un expediente."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from ..dominio import PROCESOS, TIPOS, UMBRAL_REVISION, TipoDocumento
from ..valores import fmt_porcentaje, plural
from .deuda import reglas_constancia
from .expediente import reglas_del_expediente
from .ingresos import reglas_boleta, reglas_recibo
from .modelo import DocumentoEvaluable, GrupoReglas, Regla, Solicitud
from .reclamo import reglas_reclamo
from .seguro import reglas_poliza

ReglasDeDocumento = Callable[[Solicitud, DocumentoEvaluable, date], list[Regla]]

REGLAS_POR_TIPO: dict[str, ReglasDeDocumento] = {
    "boleta_pago": reglas_boleta,
    "recibo_honorarios": reglas_recibo,
    "constancia_deuda": reglas_constancia,
    "poliza_seguro": reglas_poliza,
    "reclamo": reglas_reclamo,
}


def evaluar(solicitud: Solicitud, documentos: list[DocumentoEvaluable], hoy: date) -> list[GrupoReglas]:
    """Un grupo de reglas por documento y, al final, el grupo del expediente."""
    grupos = [_evaluar_documento(solicitud, d, hoy) for d in documentos]
    if reglas := reglas_del_expediente(solicitud, documentos):
        grupos.append(GrupoReglas("Reglas del expediente", reglas))
    return grupos


def _evaluar_documento(solicitud: Solicitud, documento: DocumentoEvaluable, hoy: date) -> GrupoReglas:
    tipo = TIPOS.get(documento.tipo)
    if tipo is None:
        no_reconocido = Regla("tipo", "Tipo de documento reconocido", "alerta", "El clasificador no reconoció el documento: requiere clasificación manual.")
        return GrupoReglas("Documento no reconocido", [no_reconocido], documento.id)
    reglas = REGLAS_POR_TIPO[documento.tipo](solicitud, documento, hoy)
    adicionales = (_confianza(documento, tipo), _pertinencia(solicitud, tipo))
    return GrupoReglas(tipo.nombre, [*reglas, *(r for r in adicionales if r is not None)], documento.id)


def _confianza(documento: DocumentoEvaluable, tipo: TipoDocumento) -> Regla | None:
    pendientes = documento.por_revisar(UMBRAL_REVISION)
    if not pendientes:
        return None
    nombres = ", ".join(tipo.etiqueta(clave) for clave in pendientes)
    return Regla(
        "confianza",
        "Campos con confianza baja",
        "alerta",
        f"{plural(len(pendientes), 'campo')} bajo el umbral de {fmt_porcentaje(UMBRAL_REVISION)}: {nombres}.",
        "Umbral de revisión humana",
    )


def _pertinencia(solicitud: Solicitud, tipo: TipoDocumento) -> Regla | None:
    proceso = PROCESOS[solicitud.proceso]
    if tipo.clave in proceso.documentos:
        return None
    return Regla(
        "pertinencia",
        "Documento pertinente para el proceso",
        "alerta",
        f"{tipo.nombre} en un expediente de {proceso.nombre.lower()}.",
    )
