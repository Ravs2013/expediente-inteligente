"""Normalización de los campos extraídos y verificación de su evidencia contra el texto del PDF."""

from __future__ import annotations

from typing import Any

from ..dominio import TipoDocumento
from ..pdf import InfoPdf
from ..valores import normalizar

MAX_CARACTERES_EVIDENCIA = 240
CONFIANZA_SIN_VALOR = 0.5
CONFIANZA_SIN_EVIDENCIA = 0.8  # por debajo del umbral de revisión: el campo pasa al analista
CONFIANZA_MAXIMA_ESCANEO = 0.95  # un escaneo no tiene texto contra el cual verificar

type Campos = dict[str, dict[str, Any]]


def leer_confianza(valor: Any) -> float:
    """Confianza entre 0 y 1; un valor no numérico cuenta como 0.5."""
    try:
        return round(min(1.0, max(0.0, float(valor))), 4)
    except (TypeError, ValueError):
        return 0.5


def normalizar_campos(tipo: TipoDocumento, crudos: dict[str, Any]) -> Campos:
    """Todos los campos del tipo de documento, con ``valor``, ``evidencia``, ``pagina`` y ``confianza``."""
    campos: Campos = {}
    for definicion in tipo.campos:
        crudo = crudos.get(definicion.clave)
        dato = crudo if isinstance(crudo, dict) else {}
        confianza, evidencia, pagina = leer_confianza(dato.get("confianza")), dato.get("evidencia"), dato.get("pagina")
        if dato.get("valor") is None:
            confianza = min(confianza, CONFIANZA_SIN_VALOR)
        campos[definicion.clave] = {
            "valor": dato.get("valor"),
            "evidencia": str(evidencia)[:MAX_CARACTERES_EVIDENCIA] if evidencia else None,
            "pagina": pagina if isinstance(pagina, int) else None,
            "confianza": confianza,
        }
    return campos


def verificar_evidencia(tipo: TipoDocumento, campos: Campos, info: InfoPdf) -> int:
    """Baja la confianza de los valores sin evidencia en el PDF y devuelve cuántos son.

    Los campos booleanos (firmas, bloqueo) solo se verifican si el modelo citó un texto: su evidencia puede ser visual.
    """
    if not info.tiene_texto:
        for campo in campos.values():
            campo["confianza"] = min(campo["confianza"], CONFIANZA_MAXIMA_ESCANEO)
        return 0
    # Sin espacios: la extracción de texto puede partir o unir palabras.
    texto = normalizar(" ".join(info.textos)).replace(" ", "")
    sin_evidencia = 0
    for definicion in tipo.campos:
        campo = campos[definicion.clave]
        evidencia = normalizar(campo["evidencia"]).replace(" ", "")
        visual = definicion.tipo == "booleano" and not evidencia
        if campo["valor"] is None or visual or (evidencia and evidencia in texto):
            continue
        campo["confianza"] = min(campo["confianza"], CONFIANZA_SIN_EVIDENCIA)
        sin_evidencia += 1
    return sin_evidencia
