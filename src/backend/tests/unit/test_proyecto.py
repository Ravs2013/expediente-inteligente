"""Consistencia entre el código, el empaquetado y las migraciones."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from app import __version__
from app.db.migrador import ErrorMigracion, leer_migraciones

RAIZ = Path(__file__).resolve().parents[2]


def test_la_version_coincide_con_pyproject():
    assert tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == __version__


def test_las_migraciones_se_ordenan_y_las_repetibles_van_al_final():
    archivos = [m.archivo for m in leer_migraciones()]
    assert archivos[0] == "V1__esquema_inicial.sql"
    assert archivos[-1].startswith("R__")


@pytest.mark.parametrize("nombres", [["esquema.sql"], ["V1__a.sql", "V01__b.sql"]])
def test_nombres_de_migracion_invalidos(tmp_path, nombres):
    for nombre in nombres:
        (tmp_path / nombre).write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(ErrorMigracion):
        leer_migraciones(tmp_path)


def test_las_consultas_de_monitoreo_usan_metricas_y_mensajes_que_existen():
    """Las alertas dejarían de avisar sin ningún error si una métrica o un registro cambia de nombre."""
    servicios = RAIZ.parent
    codigo = "\n".join(ruta.read_text(encoding="utf-8") for ruta in (*servicios.glob("*/app/**/*.py"), *servicios.glob("gateway/gateway/*.py")))
    consultas = list((servicios.parent / "observability").rglob("*.kql"))
    assert consultas
    for ruta in consultas:
        texto = ruta.read_text(encoding="utf-8")
        nombres = re.findall(r'\bname == "([^"]+)"', texto) + re.findall(r'\bmessage == "([^"]+)"', texto)
        for lista in re.findall(r"\bmessage in \(([^)]*)\)", texto):
            nombres += re.findall(r'"([^"]+)"', lista)
        for nombre in nombres:
            assert f'"{nombre}"' in codigo, f"{ruta.name}: {nombre}"
