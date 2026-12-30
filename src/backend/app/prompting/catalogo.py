"""Catálogo de prompts versionados.

Cada prompt vive en ``plantillas/<nombre>/v<N>.yaml`` y se escribe como plantilla Jinja2 con dos
partes: ``sistema`` (instrucciones) y, opcionalmente, ``usuario`` (los datos del turno). Los textos
compartidos entre prompts, como el glosario del dominio, están en ``plantillas/_comunes/<nombre>.txt``
y se usan en las plantillas como la variable global del mismo nombre (``{{ glosario }}``).

El catálogo completo se valida al cargarse, de modo que un error en una plantilla detiene el arranque
del servicio en lugar de aparecer en la primera consulta:

* cada YAML cumple el esquema ``DefinicionPrompt``;
* ``nombre`` y ``version`` coinciden con la carpeta y el nombre del archivo;
* cada prompt tiene exactamente una versión con ``activa: true``;
* las variables que usa la plantilla son exactamente las declaradas en ``variables``;
* si la plantilla usa ``ejemplos``, la carpeta del prompt tiene ``ejemplos.jsonl``.

Las plantillas se renderizan en un entorno aislado de Jinja2 sin cargador de archivos y con
``StrictUndefined``: una variable faltante es un error, no un texto vacío, y el contenido de las
variables nunca se interpreta como plantilla.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jinja2 import StrictUndefined, TemplateSyntaxError, meta
from jinja2.sandbox import SandboxedEnvironment
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import Settings

RAIZ_PLANTILLAS = Path(__file__).parent / "plantillas"
CARPETA_COMUNES = "_comunes"
VARIABLE_EJEMPLOS = "ejemplos"
_ARCHIVO_VERSION = re.compile(r"^v(\d+)\.yaml$")


class ErrorCatalogo(ValueError):
    """El catálogo, una plantilla o los valores con que se renderiza no son válidos."""


class DefinicionPrompt(BaseModel):
    """Contenido de un archivo ``v<N>.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    nombre: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    version: int = Field(ge=1)
    activa: bool
    descripcion: str = Field(min_length=10)
    variables: tuple[str, ...] = ()
    sistema: str = Field(min_length=1)
    usuario: str | None = None
    notas: str | None = Field(default=None, description="Qué cambió respecto de la versión anterior")


@dataclass(frozen=True)
class PromptRenderizado:
    """Resultado de renderizar un prompt: listo para enviarse al modelo."""

    referencia: str
    sistema: str
    usuario: str | None

    def mensajes(self) -> list[BaseMessage]:
        salida: list[BaseMessage] = [SystemMessage(self.sistema)]
        if self.usuario is not None:
            salida.append(HumanMessage(self.usuario))
        return salida


class Prompt:
    """Una versión concreta de un prompt, compilada y con sus variables verificadas."""

    def __init__(self, definicion: DefinicionPrompt, entorno: SandboxedEnvironment, ejemplos: list[dict[str, Any]] | None, origen: str) -> None:
        self.definicion = definicion
        self._ejemplos = ejemplos
        fuentes = {"sistema": definicion.sistema}
        if definicion.usuario is not None:
            fuentes["usuario"] = definicion.usuario

        self._plantillas = {}
        self._variables_por_parte: dict[str, frozenset[str]] = {}
        for parte, fuente in fuentes.items():
            try:
                arbol = entorno.parse(fuente)
                self._plantillas[parte] = entorno.from_string(fuente)
            except TemplateSyntaxError as exc:
                raise ErrorCatalogo(f"{origen} ({parte}, línea {exc.lineno}): {exc.message}") from exc
            self._variables_por_parte[parte] = frozenset(meta.find_undeclared_variables(arbol) - set(entorno.globals))

        usadas = set().union(*self._variables_por_parte.values())
        declaradas = set(definicion.variables)
        if VARIABLE_EJEMPLOS in declaradas:
            raise ErrorCatalogo(f"{origen}: '{VARIABLE_EJEMPLOS}' se inyecta desde ejemplos.jsonl y no se declara en variables")
        if VARIABLE_EJEMPLOS in usadas and ejemplos is None:
            raise ErrorCatalogo(f"{origen}: la plantilla usa '{VARIABLE_EJEMPLOS}' pero la carpeta no tiene ejemplos.jsonl")
        usadas.discard(VARIABLE_EJEMPLOS)
        if usadas != declaradas:
            detalle = []
            if faltan := sorted(usadas - declaradas):
                detalle.append(f"sin declarar: {', '.join(faltan)}")
            if sobran := sorted(declaradas - usadas):
                detalle.append(f"declaradas sin usar: {', '.join(sobran)}")
            raise ErrorCatalogo(f"{origen}: las variables no coinciden ({'; '.join(detalle)})")

    @property
    def nombre(self) -> str:
        return self.definicion.nombre

    @property
    def version(self) -> int:
        return self.definicion.version

    @property
    def activa(self) -> bool:
        return self.definicion.activa

    @property
    def referencia(self) -> str:
        """Identificador estable ``nombre@version`` que se registra en trazas y en la base de datos."""
        return f"{self.nombre}@{self.version}"

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(self.definicion.variables)

    def render(self, **valores: Any) -> PromptRenderizado:
        """Renderiza ambas partes. Exige exactamente las variables declaradas."""
        self._verificar(self.variables, valores, "render")
        sistema = self._render_parte("sistema", valores)
        usuario = self._render_parte("usuario", valores) if "usuario" in self._plantillas else None
        return PromptRenderizado(self.referencia, sistema, usuario)

    def mensajes(self, **valores: Any) -> list[BaseMessage]:
        """Atajo de ``render(...).mensajes()``."""
        return self.render(**valores).mensajes()

    def sistema(self, **valores: Any) -> str:
        """Renderiza solo la parte ``sistema``. Exige exactamente las variables que esa parte usa."""
        return self._parte("sistema", valores)

    def usuario(self, **valores: Any) -> str:
        """Renderiza solo la parte ``usuario``. Exige exactamente las variables que esa parte usa."""
        if "usuario" not in self._plantillas:
            raise ErrorCatalogo(f"{self.referencia} no tiene parte 'usuario'")
        return self._parte("usuario", valores)

    def _parte(self, parte: str, valores: Mapping[str, Any]) -> str:
        self._verificar(self._variables_por_parte[parte] - {VARIABLE_EJEMPLOS}, valores, parte)
        return self._render_parte(parte, valores)

    def _render_parte(self, parte: str, valores: Mapping[str, Any]) -> str:
        contexto = dict(valores)
        if VARIABLE_EJEMPLOS in self._variables_por_parte[parte]:
            contexto[VARIABLE_EJEMPLOS] = self._ejemplos or []
        return self._plantillas[parte].render(contexto).strip()

    def _verificar(self, requeridas: frozenset[str] | set[str], valores: Mapping[str, Any], parte: str) -> None:
        recibidas = set(valores)
        if recibidas == set(requeridas):
            return
        detalle = []
        if faltan := sorted(set(requeridas) - recibidas):
            detalle.append(f"faltan: {', '.join(faltan)}")
        if sobran := sorted(recibidas - set(requeridas)):
            detalle.append(f"no se usan: {', '.join(sobran)}")
        raise ErrorCatalogo(f"{self.referencia} ({parte}): variables incorrectas ({'; '.join(detalle)})")


class CatalogoPrompts:
    """Todas las versiones de todos los prompts, con la versión en uso de cada uno.

    La versión en uso es la marcada como ``activa`` salvo que ``versiones_fijadas`` indique otra
    (configuración ``PROMPT_VERSIONES``), lo que permite evaluar una versión candidata en un ambiente
    sin cambiar los archivos.
    """

    def __init__(self, raiz: Path | str = RAIZ_PLANTILLAS, versiones_fijadas: Mapping[str, int] | None = None) -> None:
        self.raiz = Path(raiz)
        if not self.raiz.is_dir():
            raise ErrorCatalogo(f"No existe la carpeta de plantillas: {self.raiz}")
        self._entorno = SandboxedEnvironment(
            undefined=StrictUndefined,
            autoescape=False,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=False,
        )
        self._entorno.globals.update(self._leer_comunes())
        self._prompts = self._cargar()
        self._seleccion = self._seleccionar(dict(versiones_fijadas or {}))

    def nombres(self) -> list[str]:
        return sorted(self._prompts)

    def versiones(self, nombre: str) -> list[int]:
        return sorted(self._versiones_de(nombre))

    def obtener(self, nombre: str, version: int | None = None) -> Prompt:
        """Devuelve la versión pedida o, si no se indica, la versión en uso."""
        versiones = self._versiones_de(nombre)
        elegida = self._seleccion[nombre] if version is None else version
        if elegida not in versiones:
            raise ErrorCatalogo(f"No existe {nombre}@{elegida}. Versiones disponibles: {sorted(versiones)}")
        return versiones[elegida]

    def __getitem__(self, nombre: str) -> Prompt:
        return self.obtener(nombre)

    @property
    def seleccion(self) -> dict[str, int]:
        """Versión en uso de cada prompt."""
        return dict(self._seleccion)

    def huella(self) -> str:
        """Resumen estable de las versiones en uso, p. ej. ``router@1,sintesis@2``.

        Se guarda en cada turno (``asistente.turnos.version_prompts``) para comparar métricas entre versiones.
        """
        return ",".join(f"{nombre}@{version}" for nombre, version in sorted(self._seleccion.items()))

    def _versiones_de(self, nombre: str) -> dict[int, Prompt]:
        if nombre not in self._prompts:
            raise ErrorCatalogo(f"No existe el prompt '{nombre}'. Disponibles: {', '.join(self.nombres())}")
        return self._prompts[nombre]

    def _leer_comunes(self) -> dict[str, str]:
        carpeta = self.raiz / CARPETA_COMUNES
        if not carpeta.is_dir():
            return {}
        return {archivo.stem: archivo.read_text(encoding="utf-8").strip() for archivo in sorted(carpeta.glob("*.txt"))}

    def _cargar(self) -> dict[str, dict[int, Prompt]]:
        catalogo: dict[str, dict[int, Prompt]] = {}
        for carpeta in sorted(p for p in self.raiz.iterdir() if p.is_dir() and not p.name.startswith("_")):
            ejemplos = self._leer_ejemplos(carpeta / "ejemplos.jsonl")
            versiones: dict[int, Prompt] = {}
            for archivo in sorted(carpeta.glob("*.yaml")):
                origen = f"{carpeta.name}/{archivo.name}"
                coincidencia = _ARCHIVO_VERSION.match(archivo.name)
                if not coincidencia:
                    raise ErrorCatalogo(f"{origen}: el archivo debe llamarse v<N>.yaml")
                definicion = self._leer_definicion(archivo, origen)
                if definicion.nombre != carpeta.name:
                    raise ErrorCatalogo(f"{origen}: nombre es '{definicion.nombre}' pero la carpeta es '{carpeta.name}'")
                if definicion.version != int(coincidencia.group(1)):
                    raise ErrorCatalogo(f"{origen}: version es {definicion.version} pero el archivo es {archivo.name}")
                versiones[definicion.version] = Prompt(definicion, self._entorno, ejemplos, origen)
            if not versiones:
                raise ErrorCatalogo(f"{carpeta.name}: la carpeta no tiene archivos v<N>.yaml")
            activas = sorted(v for v, p in versiones.items() if p.activa)
            if len(activas) != 1:
                problema = "ninguna versión activa" if not activas else f"varias versiones activas ({activas})"
                raise ErrorCatalogo(f"{carpeta.name}: {problema}; debe haber exactamente una con 'activa: true'")
            catalogo[carpeta.name] = versiones
        if not catalogo:
            raise ErrorCatalogo(f"{self.raiz} no contiene prompts")
        return catalogo

    def _seleccionar(self, fijadas: dict[str, int]) -> dict[str, int]:
        desconocidos = sorted(set(fijadas) - set(self._prompts))
        if desconocidos:
            raise ErrorCatalogo(f"PROMPT_VERSIONES menciona prompts inexistentes: {', '.join(desconocidos)}")
        seleccion: dict[str, int] = {}
        for nombre, versiones in self._prompts.items():
            version = fijadas.get(nombre) or next(v for v, p in versiones.items() if p.activa)
            if version not in versiones:
                raise ErrorCatalogo(f"PROMPT_VERSIONES pide {nombre}@{version}, que no existe. Versiones: {sorted(versiones)}")
            seleccion[nombre] = version
        return seleccion

    @staticmethod
    def _leer_definicion(archivo: Path, origen: str) -> DefinicionPrompt:
        try:
            datos = yaml.safe_load(archivo.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ErrorCatalogo(f"{origen}: YAML inválido: {exc}") from exc
        if not isinstance(datos, dict):
            raise ErrorCatalogo(f"{origen}: el archivo debe contener un mapa YAML")
        try:
            return DefinicionPrompt.model_validate(datos)
        except ValidationError as exc:
            errores = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'archivo'}: {e['msg']}" for e in exc.errors())
            raise ErrorCatalogo(f"{origen}: {errores}") from exc

    @staticmethod
    def _leer_ejemplos(archivo: Path) -> list[dict[str, Any]] | None:
        if not archivo.exists():
            return None
        ejemplos: list[dict[str, Any]] = []
        for numero, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), start=1):
            if not linea.strip():
                continue
            try:
                ejemplo = json.loads(linea)
            except json.JSONDecodeError as exc:
                raise ErrorCatalogo(f"{archivo.parent.name}/{archivo.name}, línea {numero}: JSON inválido ({exc.msg})") from exc
            if not isinstance(ejemplo, dict):
                raise ErrorCatalogo(f"{archivo.parent.name}/{archivo.name}, línea {numero}: cada línea debe ser un objeto JSON")
            ejemplos.append(ejemplo)
        return ejemplos


@lru_cache(maxsize=8)
def cargar_catalogo(versiones_fijadas: tuple[tuple[str, int], ...] = ()) -> CatalogoPrompts:
    """Catálogo por defecto, cargado una sola vez por combinación de versiones fijadas."""
    return CatalogoPrompts(RAIZ_PLANTILLAS, dict(versiones_fijadas))


def catalogo_de(settings: Settings) -> CatalogoPrompts:
    """Catálogo con las versiones fijadas en ``PROMPT_VERSIONES``."""
    return cargar_catalogo(tuple(sorted(settings.prompt_versiones.items())))
