"""Mide si la búsqueda en la base de conocimiento encuentra el fragmento correcto y en qué posición.

La relevancia se define por documento y texto esperado, no por identificador de fragmento: el conjunto de datos sigue
sirviendo si cambia la forma de dividir los documentos.

Uso, con ``AZURE_SEARCH_ENDPOINT``, ``GEMINI_API_KEY`` y una sesión de ``az login`` con lectura del índice::

    python -m evals.recuperacion
"""

from __future__ import annotations

import asyncio
import math
import sys

from app.acceso.modelos import Rol, Usuario
from app.asistente.rag.retriever import Fragmento, Retriever, SinBaseDeConocimiento, crear_retriever
from app.config import get_settings
from pydantic import BaseModel, ConfigDict

from .casos import DATOS

POSICIONES = (1, 3, 5)
LECTOR = Usuario("evaluacion", "Evaluación", Rol.ANALISTA, None, "evaluacion")


class Busqueda(BaseModel):
    """Una consulta y el fragmento que debería recuperar."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    consulta: str
    titulo: str
    contiene: str

    def es_relevante(self, fragmento: Fragmento) -> bool:
        return self.titulo in fragmento.title and self.contiene in fragmento.content


def cargar_busquedas() -> list[Busqueda]:
    lineas = (DATOS / "recuperacion.jsonl").read_text(encoding="utf-8").splitlines()
    return [Busqueda.model_validate_json(linea) for linea in lineas if linea.strip()]


def metricas_de_orden(relevancias: list[bool]) -> dict[str, float]:
    """``relevancias[i]`` indica si el resultado de la posición ``i`` es relevante."""
    primera = next((i for i, relevante in enumerate(relevancias) if relevante), None)
    ganancia = sum(1 / math.log2(i + 2) for i, relevante in enumerate(relevancias[:5]) if relevante)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(5, sum(relevancias))))
    return {
        **{f"acierto@{k}": float(any(relevancias[:k])) for k in POSICIONES},
        "mrr": 1 / (primera + 1) if primera is not None else 0.0,
        "ndcg@5": ganancia / ideal if ideal else 0.0,
    }


async def medir(retriever: Retriever, busquedas: list[Busqueda], limite: int = 10) -> dict[str, float]:
    """Promedio de cada métrica sobre todas las consultas."""
    filas = []
    for busqueda in busquedas:
        fragmentos = await retriever.buscar(busqueda.consulta, LECTOR, limite)
        fila = metricas_de_orden([busqueda.es_relevante(f) for f in fragmentos])
        filas.append(fila)
        print(f"{fila['mrr']:>5.2f}  {busqueda.consulta}")
    return {nombre: round(sum(f[nombre] for f in filas) / len(filas), 3) for nombre in filas[0]}


async def principal() -> int:
    retriever = crear_retriever(get_settings())
    if isinstance(retriever, SinBaseDeConocimiento):
        print("Faltan AZURE_SEARCH_ENDPOINT o GEMINI_API_KEY")
        return 2
    try:
        metricas = await medir(retriever, cargar_busquedas())
    finally:
        await retriever.cerrar()
    print("\n" + "\n".join(f"{nombre:<12}{valor}" for nombre, valor in metricas.items()))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(principal()))
