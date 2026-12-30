"""Catálogo de prompts: carga y validación de versiones, variables y renderizado con Jinja2."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import Settings
from app.prompting import CatalogoPrompts, ErrorCatalogo, cargar_catalogo, catalogo_de

PROMPTS_DEL_ASISTENTE = {"router", "agente_datos", "calificador", "reescritura", "sintesis", "fundamentacion", "relevancia", "conversacional"}
PROMPTS_DEL_PIPELINE = {"clasificacion_documento", "extraccion_campos"}


def _valores(variables: frozenset[str]) -> dict[str, str]:
    return {v: f"<{v}>" for v in variables}


def test_el_catalogo_tiene_todos_los_prompts_del_grafo_con_una_version_activa():
    catalogo = cargar_catalogo()
    assert set(catalogo.nombres()) == PROMPTS_DEL_ASISTENTE | PROMPTS_DEL_PIPELINE
    assert catalogo.huella().startswith("agente_datos@1,")
    assert "router@1" in catalogo.huella()
    assert catalogo.versiones("router") == [1, 2]
    assert catalogo["router"].version == 1
    assert catalogo.obtener("router", 2).activa is False


@pytest.mark.parametrize("nombre", sorted(PROMPTS_DEL_ASISTENTE))
def test_cada_version_renderiza_con_sus_variables_declaradas(nombre: str):
    catalogo = cargar_catalogo()
    for version in catalogo.versiones(nombre):
        prompt = catalogo.obtener(nombre, version)
        renderizado = prompt.render(**_valores(prompt.variables))
        assert renderizado.referencia == f"{nombre}@{version}"
        assert renderizado.sistema
        assert "{{" not in renderizado.sistema
        assert "{%" not in renderizado.sistema
        assert all(f"<{v}>" in (renderizado.sistema + (renderizado.usuario or "")) for v in prompt.variables)


def test_variables_faltantes_o_sobrantes_son_un_error():
    sintesis = cargar_catalogo()["sintesis"]
    valores = _valores(sintesis.variables)
    valores.pop("fuentes")
    with pytest.raises(ErrorCatalogo, match="faltan: fuentes"):
        sintesis.render(**valores)
    with pytest.raises(ErrorCatalogo, match="no se usan: extra"):
        sintesis.render(**_valores(sintesis.variables), extra="x")


def test_el_contenido_de_las_variables_no_se_interpreta_como_plantilla():
    conversacional = cargar_catalogo()["conversacional"]
    texto = conversacional.usuario(pregunta="{{ glosario }} {% for x in range(3) %}x{% endfor %}")
    assert texto == "{{ glosario }} {% for x in range(3) %}x{% endfor %}"


def test_secciones_opcionales_solo_aparecen_con_contenido():
    sintesis = cargar_catalogo()["sintesis"]
    base = _valores(sintesis.variables) | {"correccion": "", "notas": ""}
    sin = sintesis.render(**base)
    assert "CORRECCIÓN OBLIGATORIA" not in sin.sistema
    assert "NOTAS DEL ANALISTA" not in (sin.usuario or "")
    con = sintesis.render(**(base | {"correccion": "la cifra 10", "notas": "consulté los indicadores"}))
    assert "CORRECCIÓN OBLIGATORIA: elimina o corrige lo que no está en las fuentes: la cifra 10." in con.sistema
    assert "NOTAS DEL ANALISTA DE DATOS (no citables):\nconsulté los indicadores" in (con.usuario or "")


def test_el_glosario_comun_se_comparte_entre_prompts():
    catalogo = cargar_catalogo()
    router = catalogo["router"].sistema(ahora="a", nombre="n", rol="r")
    agente = catalogo["agente_datos"].sistema(max_herramientas=8)
    assert "Glosario del dominio" in router
    assert "Glosario del dominio" in agente


def test_router_candidato_incluye_los_ejemplos():
    v2 = cargar_catalogo().obtener("router", 2).sistema(ahora="a", nombre="n", rol="r")
    assert "Ejemplos de clasificación" in v2
    assert "(policy_flag: datos_sensibles)" in v2


def test_prompt_versiones_acepta_pares_y_json(monkeypatch):
    monkeypatch.setenv("PROMPT_VERSIONES", "router=2, sintesis=1")
    assert Settings(_env_file=None).prompt_versiones == {"router": 2, "sintesis": 1}
    monkeypatch.setenv("PROMPT_VERSIONES", '{"router": 2}')
    assert Settings(_env_file=None).prompt_versiones == {"router": 2}
    monkeypatch.setenv("PROMPT_VERSIONES", "")
    assert Settings(_env_file=None).prompt_versiones == {}


def test_prompt_versiones_fija_una_version_y_cambia_la_huella():
    catalogo = catalogo_de(Settings(_env_file=None, prompt_versiones={"router": 2}))
    assert catalogo["router"].version == 2
    assert "router@2" in catalogo.huella()
    with pytest.raises(ErrorCatalogo, match="no existe"):
        CatalogoPrompts(versiones_fijadas={"router": 9})
    with pytest.raises(ErrorCatalogo, match="inexistentes"):
        CatalogoPrompts(versiones_fijadas={"otro": 1})


def _escribir(raiz: Path, ruta: str, contenido: str) -> None:
    archivo = raiz / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido, encoding="utf-8")


YAML_BASE = "nombre: saludo\nversion: {v}\nactiva: {a}\ndescripcion: Prompt de prueba del catálogo.\nvariables: [x]\nsistema: 'Hola {{{{ x }}}}'\n"


@pytest.mark.parametrize(
    ("archivos", "mensaje"),
    [
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="false")}, "ninguna versión activa"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true"), "saludo/v2.yaml": YAML_BASE.format(v=2, a="true")}, "varias versiones activas"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=2, a="true")}, "version es 2"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true").replace("variables: [x]", "variables: []")}, "sin declarar: x"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true").replace("variables: [x]", "variables: [x, y]")}, "declaradas sin usar: y"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true").replace("Hola {{ x }}", "{{ x }} {{ ejemplos }}")}, "ejemplos.jsonl"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true").replace("Hola {{ x }}", "Hola {% if x %}")}, "línea"),
        ({"saludo/v1.yaml": YAML_BASE.format(v=1, a="true") + "temperatura: 0.2\n"}, "temperatura"),
        ({"saludo/version1.yaml": YAML_BASE.format(v=1, a="true")}, "v<N>.yaml"),
    ],
)
def test_catalogos_invalidos_se_rechazan_al_cargar(tmp_path: Path, archivos: dict[str, str], mensaje: str):
    for ruta, contenido in archivos.items():
        _escribir(tmp_path, ruta, contenido)
    with pytest.raises(ErrorCatalogo, match=mensaje):
        CatalogoPrompts(tmp_path)
