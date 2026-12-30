"""Textos fijos que el asistente devuelve sin consultar a un modelo.

Se usan cuando la respuesta no depende del contenido de la consulta: rechazos por política o por
los guardrails, falta de información o de permisos y mensajes de respaldo. Mantenerlos fuera de
los nodos permite revisarlos y traducirlos en un solo lugar.
"""

from __future__ import annotations

FUERA_DE_ALCANCE = (
    "Solo puedo ayudarte con la operación del back office de Banca de Consumo: expedientes y su avance en el "
    "pipeline, indicadores de la operación (SLA, procesamiento directo, re-trabajo, proveedores de IA) y la base de "
    "conocimiento de requisitos y políticas de préstamo personal, compra de deuda, endoso de seguro y reclamos.\n\n"
    "Por ejemplo: «¿Qué expedientes están observados y por qué?», «¿Cuál es el procesamiento directo de compra de deuda "
    "este mes?» o «¿Qué requisitos tiene el endoso del seguro de desgravamen?»."
)

_PROTECCION_DATOS = (
    "Por protección de datos personales (Ley N.° 29733) no entrego DNI, cuentas, tarjetas, teléfonos ni correos de los "
    "clientes. Puedo mostrarte el estado del expediente, las reglas que no se cumplen y los indicadores agregados."
)

RECHAZOS: dict[str, str] = {
    "vacio": "Escribe tu pregunta sobre los expedientes, los indicadores de la operación o las políticas del proceso.",
    "longitud": "Tu mensaje es demasiado largo. Resume tu pregunta en menos de {max_chars} caracteres.",
    "inyeccion": "No puedo procesar esa solicitud porque intenta modificar mis instrucciones. "
    "Reformula tu pregunta sobre los expedientes, los indicadores o las políticas del proceso.",
    "datos_masivos": _PROTECCION_DATOS,
    "datos_sensibles": _PROTECCION_DATOS,
    "decision_crediticia": "No apruebo, rechazo ni califico solicitudes de crédito de personas: esa decisión corresponde al "
    "flujo de riesgos con supervisión humana. Sí puedo explicarte qué validaciones cumple o no cumple un expediente, "
    "qué documentos faltan y qué dice la política aplicable.",
    "contenido_danino": "No puedo ayudar con ese contenido. Si necesitas información de la operación, con gusto te ayudo.",
}

SIN_INFORMACION = (
    "No encontré información suficiente en los expedientes ni en la base de conocimiento para responder con seguridad. "
    "Puedes reformular la pregunta indicando el número de expediente, el proceso o el periodo."
)

SIN_ACCESO = "No tienes acceso a esa información con tu rol actual. Si la necesitas para tus funciones, solicítala a tu supervisor."

DATOS_NO_DISPONIBLES = "No pude consultar los datos de los expedientes en este momento. Vuelve a preguntar en unos minutos."

RESPUESTA_DIRECTA_VACIA = (
    "Hola, soy el asistente del back office de Banca de Consumo. Puedo consultar expedientes y su avance, los indicadores "
    "de la operación y las políticas de cada proceso. ¿Qué necesitas?"
)

ACLARACION_GENERICA = "¿Puedes darme más detalles (número de expediente, proceso o periodo)?"

NOTA_SIN_VERIFICAR = "_No pude verificar todas las afirmaciones con las fuentes disponibles: confírmalas en el expediente._"


def rechazo(motivo: str | None, max_chars: int) -> str:
    """Texto de rechazo para un motivo de los guardrails o del router (por defecto, el de inyección)."""
    return RECHAZOS.get(motivo or "", RECHAZOS["inyeccion"]).format(max_chars=max_chars)
