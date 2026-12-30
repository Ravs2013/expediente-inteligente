"""Escribe los expedientes de prueba en una carpeta: ``python -m tests.documentos CARPETA``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.expedientes.valores import hoy_lima

from .casos import CLAVES, crear_caso


def exportar(carpeta: Path) -> None:
    for numero, clave in enumerate(CLAVES, start=1):
        caso = crear_caso(clave, hoy_lima())
        destino = carpeta / f"{numero:02d}-{clave}"
        destino.mkdir(parents=True, exist_ok=True)
        for documento in caso.documentos:
            (destino / documento.nombre).write_bytes(documento.pdf)
        datos = {
            "descripcion": caso.descripcion,
            "resultado_esperado": caso.estado.value,
            "proceso": caso.proceso,
            "canal": caso.canal,
            "region": caso.region,
            "cliente": caso.cliente,
            "dni": caso.dni,
            **caso.solicitud,
        }
        (destino / "solicitud.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python -m tests.documentos CARPETA")
    exportar(Path(sys.argv[1]))
