"""Fuentes citables de una respuesta: construcción, presupuesto de tokens, formato y citas.

Las fuentes son de dos tipos: resultados de herramientas MCP (expedientes e indicadores) y fragmentos de
documentos recuperados de Azure AI Search. Cada una recibe un número correlativo, que es el que el modelo
usa para citar (``[1]``, ``[2]``).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

MARCA_RECORTE = "[…recortado]"
TITULOS_DE_HERRAMIENTAS = {
    "buscar_expedientes": "Bandeja de expedientes",
    "obtener_expediente": "Detalle del expediente",
    "historial_expediente": "Línea de tiempo del expediente",
    "reglas_fallidas": "Reglas que más fallan",
    "estadisticas_expedientes": "Indicadores de expedientes",
    "sla_en_riesgo": "Expedientes con el SLA en riesgo",
    "rendimiento_pipeline": "Rendimiento del pipeline",
    "carga_analistas": "Carga por analista",
}
_CITA = re.compile(r"\[(\d{1,2})\]")
_MIN_TOKENS_UTILES = 120


def estimar_tokens(texto: str) -> int:
    """Estimación por caracteres (``ceil(caracteres / 4)``).

    Sirve para repartir el presupuesto de contexto; cada proveedor tokeniza distinto y el consumo real es
    el que reporta la API.
    """
    return math.ceil(len(texto) / 4)


@dataclass
class ReportePresupuesto:
    """Qué hizo el presupuesto con las fuentes de un turno."""

    tokens: int = 0
    recortadas: list[int] = field(default_factory=list)
    descartadas: list[int] = field(default_factory=list)


def _titulo_de_consulta(herramienta: str, argumentos: dict[str, Any]) -> str:
    """Nombre legible de una consulta al gateway: ``Bandeja de expedientes (estado: observado)``."""
    filtros = ", ".join(f"{clave.replace('_', ' ')}: {valor}" for clave, valor in argumentos.items())
    return TITULOS_DE_HERRAMIENTAS.get(herramienta, herramienta) + (f" ({filtros})" if filtros else "")


def construir_fuentes(evidence: list[dict[str, Any]], documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Numera las fuentes: primero los datos del sistema (llamadas exitosas), luego los documentos por relevancia."""
    fuentes: list[dict[str, Any]] = []
    for e in evidence:
        if e.get("status") != "ok":
            continue
        titulo = _titulo_de_consulta(e["tool"], e.get("args") or {})
        fuentes.append({"n": len(fuentes) + 1, "tipo": "sistema", "titulo": titulo, "contenido": e["content"], "ref": e["tool"]})
    for d in documents:
        titulo = d.get("title") or "Documento"
        if d.get("page"):
            titulo += f" (pág. {d['page']})"
        fuentes.append(
            {
                "n": len(fuentes) + 1,
                "tipo": d.get("doc_type") or "documento",
                "titulo": titulo,
                "contenido": d.get("content", ""),
                "ref": d.get("source_uri") or d.get("id"),
            }
        )
    return fuentes


def _recortar(texto: str, max_tokens: int) -> str:
    limite = max(max_tokens * 4 - len(MARCA_RECORTE) - 1, 0)
    corte = texto[:limite]
    espacio = corte.rfind(" ")
    if espacio > limite * 0.8:
        corte = corte[:espacio]
    return f"{corte.rstrip()} {MARCA_RECORTE}"


def ajustar_a_presupuesto(fuentes: list[dict[str, Any]], max_tokens: int, max_tokens_por_fuente: int) -> tuple[list[dict[str, Any]], ReportePresupuesto]:
    """Limita el contenido de las fuentes a un presupuesto de tokens.

    Cada fuente se recorta a ``max_tokens_por_fuente``. Luego se conservan en orden (datos del sistema
    primero, documentos de mayor a menor relevancia) mientras quepan en ``max_tokens``; la fuente que no
    cabe completa se recorta al espacio restante y las siguientes se descartan. Así los números de las
    fuentes conservadas siguen siendo correlativos.
    """
    reporte = ReportePresupuesto()
    salida: list[dict[str, Any]] = []
    restante = max_tokens
    for fuente in fuentes:
        if restante < _MIN_TOKENS_UTILES:
            reporte.descartadas.append(fuente["n"])
            continue
        contenido = fuente["contenido"]
        limite = min(max_tokens_por_fuente, restante)
        if estimar_tokens(contenido) > limite:
            contenido = _recortar(contenido, limite)
            reporte.recortadas.append(fuente["n"])
        costo = estimar_tokens(contenido)
        restante -= costo
        reporte.tokens += costo
        salida.append({**fuente, "contenido": contenido})
    return salida, reporte


def formatear_fuentes(fuentes: list[dict[str, Any]]) -> str:
    """Bloques ``<fuente>`` para el prompt.

    El contenido es externo (herramientas y documentos): se neutraliza el cierre de la etiqueta para que un
    texto no pueda salir del bloque y hacerse pasar por instrucciones.
    """
    bloques = []
    for f in fuentes:
        contenido = f["contenido"].replace("</fuente>", "</ fuente>")
        titulo = f["titulo"][:160].replace('"', "'")
        bloques.append(f'<fuente id="{f["n"]}" tipo="{f["tipo"]}" titulo="{titulo}">\n{contenido}\n</fuente>')
    return "\n\n".join(bloques)


def extraer_citas(respuesta: str, fuentes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fuentes efectivamente citadas en la respuesta, en orden numérico."""
    usados = sorted({int(n) for n in _CITA.findall(respuesta)})
    por_n = {f["n"]: f for f in fuentes}
    return [{"n": n, "tipo": por_n[n]["tipo"], "titulo": por_n[n]["titulo"], "ref": por_n[n]["ref"]} for n in usados if n in por_n]
