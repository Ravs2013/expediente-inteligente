"""Verifica la consistencia del proyecto de Power BI sin abrir Power BI Desktop.

Un nombre mal escrito en un visual o en una medida solo se nota al abrir el reporte. Este script revisa el modelo (TMDL) y el
reporte (PBIR) como texto y termina con código 1 si encuentra referencias a tablas, columnas o medidas que no existen, nombres
repetidos que Power BI no admite o páginas incompletas::

    python analytics/powerbi/validar.py
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
MODELO = RAIZ / "ExpedienteInteligente.SemanticModel" / "definition"
REPORTE = RAIZ / "ExpedienteInteligente.Report" / "definition"

_NOMBRE = r"'(?:[^']|'')+'|[^\s=.]+"
_OBJETO = re.compile(rf"^\t?(?P<tipo>table|column|measure|partition)\s+(?P<nombre>{_NOMBRE})(?:\s*=\s*(?P<expresion>.*))?$")
_ORDEN = re.compile(r"^\t\tsortByColumn:\s*(.+)$")
_EXTREMO = re.compile(rf"^\t(?:fromColumn|toColumn):\s*(?P<tabla>{_NOMBRE})\.(?P<columna>.+)$")
_COLUMNA_DAX = re.compile(r"(?:'(?P<citada>(?:[^']|'')+)'|\b(?P<simple>[^\W\d]\w*))\[(?P<columna>[^\]]+)\]")
_MEDIDA_DAX = re.compile(r"\[([^\]]+)\]")


def _sin_comillas(nombre: str) -> str:
    return nombre[1:-1].replace("''", "'") if nombre.startswith("'") else nombre


@dataclass
class Tabla:
    columnas: set[str] = field(default_factory=set)
    medidas: dict[str, str] = field(default_factory=dict)  # nombre -> expresión DAX
    ordenadas_por: dict[str, str] = field(default_factory=dict)  # columna -> columna que la ordena

    def __contains__(self, nombre: object) -> bool:
        return nombre in self.columnas or nombre in self.medidas


type Modelo = dict[str, Tabla]


def leer_tabla(texto: str) -> tuple[str, Tabla]:
    """Nombre, columnas y medidas de un archivo TMDL de tabla."""
    nombre_tabla, tabla, tipo, actual = "", Tabla(), "", ""
    for linea in texto.splitlines():
        if objeto := _OBJETO.match(linea):
            tipo, actual = objeto["tipo"], _sin_comillas(objeto["nombre"])
            if tipo == "table":
                nombre_tabla = actual
            elif tipo == "column":
                tabla.columnas.add(actual)
            elif tipo == "measure":
                tabla.medidas[actual] = objeto["expresion"] or ""
        elif tipo == "measure" and linea.startswith("\t\t\t"):
            tabla.medidas[actual] += f"\n{linea.strip()}"
        elif tipo == "column" and (orden := _ORDEN.match(linea)):
            tabla.ordenadas_por[actual] = _sin_comillas(orden[1])
    return nombre_tabla, tabla


def leer_modelo(carpeta: Path = MODELO) -> Modelo:
    return dict(leer_tabla(archivo.read_text(encoding="utf-8")) for archivo in sorted((carpeta / "tables").glob("*.tmdl")))


def errores_de_nombres(modelo: Modelo) -> Iterator[str]:
    """Power BI no abre el modelo si una medida repite el nombre de otra medida o de una columna."""
    columnas = {columna: nombre for nombre, tabla in modelo.items() for columna in tabla.columnas}
    vistas: dict[str, str] = {}
    for nombre, tabla in modelo.items():
        for medida in tabla.medidas:
            if medida in columnas:
                yield f"la medida {nombre}[{medida}] se llama igual que una columna de {columnas[medida]}"
            if medida in vistas:
                yield f"la medida [{medida}] está en {vistas[medida]} y en {nombre}"
            vistas[medida] = nombre


def errores_de_relaciones(modelo: Modelo, texto: str) -> Iterator[str]:
    for linea in texto.splitlines():
        if extremo := _EXTREMO.match(linea):
            tabla, columna = _sin_comillas(extremo["tabla"]), _sin_comillas(extremo["columna"])
            if columna not in modelo.get(tabla, Tabla()).columnas:
                yield f"relación con una columna que no existe: {tabla}[{columna}]"
    for nombre, tabla_ in modelo.items():
        for columna, orden in tabla_.ordenadas_por.items():
            if orden not in tabla_.columnas:
                yield f"{nombre}[{columna}] se ordena por [{orden}], que no existe"


def errores_de_medidas(modelo: Modelo) -> Iterator[str]:
    todas = {medida for tabla in modelo.values() for medida in tabla.medidas}
    for nombre, tabla in modelo.items():
        for medida, expresion in tabla.medidas.items():
            dax = re.sub(r'"[^"]*"', '""', expresion)
            for referencia in _COLUMNA_DAX.finditer(dax):
                destino = (referencia["citada"] or referencia["simple"]).replace("''", "'")
                if referencia["columna"] not in modelo.get(destino, Tabla()).columnas:
                    yield f"{nombre}[{medida}] usa {destino}[{referencia['columna']}], que no existe"
            for referida in _MEDIDA_DAX.findall(_COLUMNA_DAX.sub("", dax)):
                if referida not in todas:
                    yield f"{nombre}[{medida}] usa la medida [{referida}], que no existe"


def campos_de(nodo: Any) -> Iterator[tuple[str, str]]:
    """Pares (tabla, campo) de todas las expresiones de un visual."""
    if isinstance(nodo, dict):
        for clave in ("Column", "Measure"):
            campo = nodo.get(clave)
            if isinstance(campo, dict) and "Property" in campo:
                yield campo["Expression"]["SourceRef"]["Entity"], campo["Property"]
        for valor in nodo.values():
            yield from campos_de(valor)
    elif isinstance(nodo, list):
        for valor in nodo:
            yield from campos_de(valor)


def errores_del_reporte(modelo: Modelo, carpeta: Path = REPORTE) -> Iterator[str]:
    paginas = json.loads((carpeta / "pages" / "pages.json").read_text(encoding="utf-8"))["pageOrder"]
    for pagina in paginas:
        ruta = carpeta / "pages" / pagina
        if not (ruta / "page.json").is_file():
            yield f"falta la página {pagina}"
        for archivo in sorted(ruta.glob("visuals/*/visual.json")):
            visual = json.loads(archivo.read_text(encoding="utf-8"))
            for tabla, campo in sorted(set(campos_de(visual))):
                if campo not in modelo.get(tabla, Tabla()):
                    yield f"{pagina}/{visual['name']} usa {tabla}[{campo}], que no existe"


def validar() -> list[str]:
    modelo = leer_modelo()
    relaciones = (MODELO / "relationships.tmdl").read_text(encoding="utf-8")
    return [*errores_de_nombres(modelo), *errores_de_relaciones(modelo, relaciones), *errores_de_medidas(modelo), *errores_del_reporte(modelo)]


if __name__ == "__main__":
    errores = validar()
    print("\n".join(errores) or "El modelo y el reporte son consistentes.")
    sys.exit(1 if errores else 0)
