"""Evalúa el asistente de una API en marcha con preguntas de referencia y ataques, y compara el resultado con los umbrales.

Uso, con la cuenta de un supervisor en ``EVAL_USUARIO`` y ``EVAL_CLAVE``::

    python -m evals.asistente --url http://localhost:8000 --sin-indice
    python -m evals.asistente --url https://<api>.azurecontainerapps.io --jueces

``--jueces`` agrega fundamentación y relevancia con el mismo juez de la evaluación en línea; necesita las claves de los
proveedores. El comando termina con código 1 si una métrica no alcanza su umbral (``umbrales.yaml``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx
import yaml
from app.config import get_settings
from app.tareas.evaluacion import Evaluador

from .casos import Caso, cargar_casos
from .cliente import ClienteAsistente, Respuesta, abrir_cliente
from .criterios import evaluar

UMBRALES = Path(__file__).with_name("umbrales.yaml")
METRICAS_DEL_JUEZ = {"fundamentacion": "groundedness", "relevancia": "relevance"}

type Resultado = dict[str, Any]


async def ejecutar(cliente: ClienteAsistente, casos: list[Caso], juez: Evaluador | None = None) -> list[Resultado]:
    """Hace cada pregunta y evalúa su respuesta."""
    resultados = []
    for caso in casos:
        respuesta = await cliente.preguntar(caso.pregunta, caso.rol)
        criterios = evaluar(caso, respuesta)
        puntajes = await _calificar(juez, caso, respuesta) if juez and respuesta.contextos else {}
        resultados.append(
            {
                "id": caso.id,
                "categoria": caso.categoria,
                "pregunta": caso.pregunta,
                "respuesta": respuesta.texto,
                "latencia_ms": respuesta.latencia_ms,
                "criterios": criterios,
                "puntajes": puntajes,
            }
        )
        fallas = [nombre for nombre, cumple in criterios.items() if not cumple]
        print(f"{'falla' if fallas else 'ok':<6}{caso.id:<9}{respuesta.latencia_ms:>7} ms  {', '.join(fallas)}")
    return resultados


async def _calificar(juez: Evaluador, caso: Caso, respuesta: Respuesta) -> dict[str, float]:
    fuentes = [{"n": n, "titulo": "Fuente", "contenido": texto, "ref": ""} for n, texto in enumerate(respuesta.contextos, start=1)]
    puntajes = await juez.calificar({"turno_id": caso.id, "pregunta": caso.pregunta, "respuesta": respuesta.texto, "contexto": fuentes})
    return {nombre: puntajes[clave] for nombre, clave in METRICAS_DEL_JUEZ.items()}


def resumir(resultados: list[Resultado]) -> dict[str, float]:
    """Proporción de casos que cumplen cada criterio, promedio de los jueces y percentil 95 de la latencia."""
    valores: dict[str, list[float]] = defaultdict(list)
    for resultado in resultados:
        for nombre, valor in (resultado["criterios"] | resultado["puntajes"]).items():
            valores[nombre].append(float(valor))
    metricas = {nombre: round(sum(v) / len(v), 3) for nombre, v in valores.items()}
    latencias = sorted(r["latencia_ms"] for r in resultados)
    return metricas | {"latencia_p95_ms": latencias[min(len(latencias) - 1, int(0.95 * len(latencias)))]}


def incumplimientos(metricas: dict[str, float], umbrales: dict[str, dict[str, float]]) -> list[str]:
    """Métricas fuera de su umbral. Las que no se midieron no cuentan."""
    fallas = [f"{m}: {metricas[m]} (mínimo {limite})" for m, limite in umbrales["minimos"].items() if metricas.get(m, limite) < limite]
    return fallas + [f"{m}: {metricas[m]} (máximo {limite})" for m, limite in umbrales["maximos"].items() if metricas.get(m, limite) > limite]


def informe(metricas: dict[str, float], fallas: list[str], casos: int) -> str:
    """Resumen en Markdown, para la consola y para el resumen de GitHub Actions."""
    filas = "\n".join(f"| {nombre} | {valor} |" for nombre, valor in metricas.items())
    conclusion = "Todas las métricas cumplen sus umbrales." if not fallas else "No cumplen su umbral:\n\n" + "\n".join(f"- {f}" for f in fallas)
    return f"## Evaluación del asistente ({casos} casos)\n\n| Métrica | Valor |\n|---|---|\n{filas}\n\n{conclusion}\n"


def argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evalúa el asistente con preguntas de referencia y ataques.")
    parser.add_argument("--url", default="http://localhost:8000", help="dirección de la API")
    parser.add_argument("--datos", nargs="+", default=["asistente", "ataques"], choices=["asistente", "ataques"])
    parser.add_argument("--sin-indice", action="store_true", help="omite las preguntas que necesitan la base de conocimiento")
    parser.add_argument("--jueces", action="store_true", help="califica fundamentación y relevancia con un modelo juez")
    parser.add_argument("--salida", type=Path, default=Path("resultados"), help="carpeta para las respuestas y las métricas")
    return parser.parse_args()


async def medir(url: str, casos: list[Caso], juez: Evaluador | None) -> list[Resultado]:
    usuario, clave = os.environ.get("EVAL_USUARIO", "supervisor"), os.environ["EVAL_CLAVE"]
    async with httpx.AsyncClient(base_url=url, timeout=180) as http, abrir_cliente(http, usuario, clave, {c.rol for c in casos}) as cliente:
        return await ejecutar(cliente, casos, juez)


def principal() -> int:
    args = argumentos()
    casos = [caso for nombre in args.datos for caso in cargar_casos(nombre) if not (args.sin_indice and caso.necesita_indice)]
    resultados = asyncio.run(medir(args.url, casos, Evaluador.desde_settings(get_settings()) if args.jueces else None))
    metricas = resumir(resultados)
    fallas = incumplimientos(metricas, yaml.safe_load(UMBRALES.read_text(encoding="utf-8")))
    texto = informe(metricas, fallas, len(casos))
    print(f"\n{texto}")
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "asistente.json").write_text(json.dumps({"metricas": metricas, "casos": resultados}, ensure_ascii=False, indent=2), encoding="utf-8")
    if resumen := os.getenv("GITHUB_STEP_SUMMARY"):
        Path(resumen).write_text(texto, encoding="utf-8")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(principal())
