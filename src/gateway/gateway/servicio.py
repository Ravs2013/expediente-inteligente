"""Lo que tienen en común todas las herramientas: autorización, caché, errores tipados, minimización y auditoría."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from cachetools import TTLCache

from .config import Settings
from .errores import ErrorHerramienta
from .identidad import Identidad, identidad_actual
from .minimizacion import ajustar_tamano, preparar
from .permisos import permitido

log = logging.getLogger("expediente.gateway")
auditoria = logging.getLogger("expediente.auditoria")

FUENTE = "Expedientes de Banca de Consumo (vistas minimizadas de PostgreSQL)"
LIMA = ZoneInfo("America/Lima")

type Consulta = Callable[..., Awaitable[dict[str, Any]]]


class Servicio:
    def __init__(self, settings: Settings) -> None:
        self._sal = settings.sal_seudonimos.get_secret_value()
        self._max_caracteres = settings.max_caracteres_respuesta
        self._cache: TTLCache[str, dict[str, Any]] = TTLCache(maxsize=settings.cache_entradas, ttl=settings.cache_segundos)

    async def ejecutar(self, herramienta: str, consulta: Consulta, **argumentos: Any) -> dict[str, Any]:
        """Autoriza y ejecuta ``consulta(**argumentos)``, y deja constancia de quién la pidió."""
        identidad = identidad_actual()
        if not permitido(herramienta, identidad.rol):
            self._auditar("acceso_denegado", herramienta, identidad, argumentos, nivel=logging.WARNING)
            raise ErrorHerramienta(
                "permiso", f"El rol {identidad.rol.value} no puede usar {herramienta}.", sugerencia="Indica que esa información es para supervisores."
            )
        inicio, resultado = time.perf_counter(), "ok"
        clave = f"{herramienta}:{json.dumps(argumentos, sort_keys=True)}"
        datos = self._cache.get(clave)
        en_cache = datos is not None
        try:
            if datos is None:
                datos = self._cache[clave] = await self._consultar(herramienta, consulta, argumentos)
        except ErrorHerramienta as error:
            resultado = error.tipo
            raise
        else:
            return datos
        finally:
            latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
            self._auditar("llamada_herramienta", herramienta, identidad, argumentos, resultado=resultado, en_cache=en_cache, latencia_ms=latencia_ms)

    async def _consultar(self, herramienta: str, consulta: Consulta, argumentos: dict[str, Any]) -> dict[str, Any]:
        try:
            datos = await consulta(**argumentos)
        except ErrorHerramienta:
            raise
        except Exception as exc:
            log.exception("La consulta falló", extra={"herramienta": herramienta})
            raise ErrorHerramienta("transitorio", "La base de datos no respondió. Intenta de nuevo en unos segundos.") from exc
        cabecera = {"fuente": FUENTE, "herramienta": herramienta, "consultado": f"{datetime.now(LIMA):%Y-%m-%d %H:%M}"}
        return ajustar_tamano({**cabecera, **preparar(datos)}, self._max_caracteres)

    def _auditar(self, evento: str, herramienta: str, identidad: Identidad, argumentos: dict[str, Any], *, nivel: int = logging.INFO, **datos: Any) -> None:
        auditoria.log(
            nivel,
            evento,
            extra={
                "evento": evento,
                "herramienta": herramienta,
                "usuario": identidad.seudonimo(self._sal),
                "rol": identidad.rol.value,
                "argumentos": {clave: valor for clave, valor in argumentos.items() if valor is not None},
                "request_id": identidad.request_id,
                **datos,
            },
        )
