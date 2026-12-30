"""Motor de reglas: validaciones por documento, cruces entre documentos y recomendación.

Son funciones puras: reciben la solicitud, los campos extraídos (con las correcciones del analista) y la fecha de
referencia, y no consultan la base de datos ni los modelos.

Estados de una regla: ``ok`` (se cumple), ``alerta`` (requiere el criterio del analista e impide el procesamiento directo),
``falla`` (no se cumple: el expediente se observa) y ``na`` (no aplica con los datos disponibles).
"""

from .decision import Decision, decidir, decidir_sin_documentos
from .evaluacion import evaluar
from .modelo import DocumentoEvaluable, GrupoReglas, Regla, Solicitud, grupo_no_procesables

__all__ = [
    "Decision",
    "DocumentoEvaluable",
    "GrupoReglas",
    "Regla",
    "Solicitud",
    "decidir",
    "decidir_sin_documentos",
    "evaluar",
    "grupo_no_procesables",
]
