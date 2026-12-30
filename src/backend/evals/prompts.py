"""Compara versiones del prompt del router con las intenciones esperadas en los casos de referencia.

Sirve para decidir si una versión candidata (``activa: false``) puede reemplazar a la vigente. Usa el mismo modelo rápido y el
mismo respaldo que el asistente, y necesita las claves de los proveedores::

    python -m evals.prompts --versiones 1 2
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from collections import defaultdict
from dataclasses import dataclass

from app.asistente.dependencias import MAX_TOKENS_RAPIDO, ModeloEstructurado
from app.asistente.graph.nodes import ahora_lima
from app.asistente.graph.schemas import RouteDecision
from app.config import get_settings
from app.modelos.chat import crear_cadena
from app.modelos.salida_estructurada import ErrorSalidaEstructurada, SalidaEstructurada
from app.prompting import catalogo_de
from app.prompting.catalogo import Prompt

from .casos import Caso, cargar_casos


@dataclass(frozen=True)
class Prediccion:
    caso: Caso
    obtenida: str | None  # None: ningún modelo entregó una clasificación válida
    latencia_ms: int

    @property
    def acierta(self) -> bool:
        return self.obtenida == self.caso.intencion


async def clasificar(router: ModeloEstructurado[RouteDecision], prompt: Prompt, casos: list[Caso], pausa_s: float) -> list[Prediccion]:
    predicciones = []
    for caso in casos:
        mensajes = prompt.mensajes(ahora=ahora_lima(), nombre="Evaluación", rol=caso.rol.value, historial="(sin historial)", pregunta=caso.pregunta)
        inicio = time.perf_counter()
        try:
            obtenida: str | None = (await router.ainvoke(mensajes)).intent
        except ErrorSalidaEstructurada:
            obtenida = None
        predicciones.append(Prediccion(caso, obtenida, int((time.perf_counter() - inicio) * 1000)))
        await asyncio.sleep(pausa_s)
    return predicciones


def exactitud(predicciones: list[Prediccion]) -> dict[str, float]:
    """Proporción de aciertos total y por intención."""
    grupos: dict[str, list[bool]] = defaultdict(list)
    for p in predicciones:
        grupos["total"].append(p.acierta)
        grupos[str(p.caso.intencion)].append(p.acierta)
    return {nombre: round(sum(aciertos) / len(aciertos), 3) for nombre, aciertos in grupos.items()}


def informe(version: int, predicciones: list[Prediccion]) -> str:
    lineas = [f"router@{version}: {sum(p.latencia_ms for p in predicciones) // len(predicciones)} ms en promedio"]
    lineas += [f"  {nombre:<18}{valor:.0%}" for nombre, valor in exactitud(predicciones).items()]
    lineas += [f"  {p.caso.id}: se esperaba {p.caso.intencion}, respondió {p.obtenida}" for p in predicciones if not p.acierta]
    return "\n".join(lineas)


async def principal(versiones: list[int], pausa_s: float) -> int:
    settings = get_settings()
    rapidos = crear_cadena(settings, settings.modelo_rapido, settings.modelo_rapido_respaldo, settings.esfuerzo_rapido, max_tokens=MAX_TOKENS_RAPIDO)
    router = SalidaEstructurada(rapidos, RouteDecision, max_reparaciones=settings.salida_reparaciones)
    casos = [caso for caso in cargar_casos("asistente") if caso.intencion]
    for version in versiones:
        print(informe(version, await clasificar(router, catalogo_de(settings).obtener("router", version), casos, pausa_s)), end="\n\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compara versiones del prompt del router.")
    parser.add_argument("--versiones", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--pausa", type=float, default=2.0, help="segundos entre llamadas, por los límites por minuto de los proveedores")
    args = parser.parse_args()
    sys.exit(asyncio.run(principal(args.versiones, args.pausa)))
