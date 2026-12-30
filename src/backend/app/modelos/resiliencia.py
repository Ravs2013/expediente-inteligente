"""Reintentos, respaldo entre proveedores y registro de cada llamada a un modelo (ADR 0004).

1. Un error reintentable (límite por minuto, 5xx, tiempo agotado, red, respuesta inválida) se repite con el mismo proveedor
   hasta ``intentos_maximos`` veces, con espera exponencial y respetando el ``Retry-After`` razonable.
2. Un error no reintentable (clave inválida, sin permiso, modelo inexistente, cuota diaria) se propaga de inmediato.
3. Quien llama pasa entonces al siguiente proveedor: ``con_respaldo`` en el pipeline, y los respaldos de LangChain o
   ``SalidaEstructurada`` en el asistente.
4. El circuito de cada proveedor evita repetir los reintentos cuando está caído.

Cada intento se entrega a los observadores registrados con ``observar``.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import random
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal

from ..config import Settings
from .circuito import Circuito
from .errores import ErrorProveedor, SinProveedorDisponible, TipoError, clasificar_error, descripcion

log = logging.getLogger("expediente.modelos.resiliencia")

type Tokens = tuple[int | None, int | None]


# ------------------------------------------------------------------ política
@dataclass(frozen=True)
class Politica:
    """Reintentos ante errores reintentables y parámetros de los circuitos."""

    intentos_maximos: int = 3
    espera_inicial_s: float = 1.0
    espera_maxima_s: float = 12.0
    circuito_umbral: int = 5
    circuito_enfriamiento_s: float = 120.0

    @classmethod
    def desde_settings(cls, settings: Settings) -> Politica:
        return cls(
            intentos_maximos=settings.llm_intentos_maximos,
            espera_inicial_s=settings.llm_espera_inicial_s,
            espera_maxima_s=settings.llm_espera_maxima_s,
            circuito_umbral=settings.circuito_umbral_fallos,
            circuito_enfriamiento_s=settings.circuito_enfriamiento_s,
        )

    def espera(self, intento: int, sugerida: float | None = None) -> float:
        """Espera antes del siguiente intento: exponencial con variación aleatoria, o la que sugiere el proveedor."""
        base = min(self.espera_maxima_s, self.espera_inicial_s * 2 ** (intento - 1))
        if sugerida is not None:
            return min(self.espera_maxima_s, max(sugerida, base / 2))
        return min(self.espera_maxima_s, base + random.uniform(0, base / 4))  # noqa: S311 - no es criptográfico


_politica = Politica()
_circuitos: dict[str, Circuito] = {}


def configurar(politica: Politica) -> None:
    """Fija la política del proceso y reinicia los circuitos. Se llama una vez, al arrancar."""
    global _politica
    _politica = politica
    _circuitos.clear()


def circuito(proveedor: str) -> Circuito:
    if proveedor not in _circuitos:
        _circuitos[proveedor] = Circuito(proveedor, _politica.circuito_umbral, _politica.circuito_enfriamiento_s)
    return _circuitos[proveedor]


# ------------------------------------------------------------------ contexto y observación
@dataclass(frozen=True)
class ContextoLlamada:
    """De dónde viene una llamada; se guarda con cada intento."""

    origen: Literal["chat", "pipeline", "evaluacion"] = "pipeline"
    operacion: str | None = None
    expediente_id: str | None = None
    documento_id: str | None = None
    hilo_id: str | None = None
    turno_id: str | None = None
    usuario_hash: str | None = None


_contexto: contextvars.ContextVar[ContextoLlamada | None] = contextvars.ContextVar("contexto_llamada", default=None)


def contexto_actual() -> ContextoLlamada:
    return _contexto.get() or ContextoLlamada()


@contextmanager
def en_contexto(**campos: Any) -> Iterator[None]:
    """Agrega campos al contexto de las llamadas que ocurran dentro del bloque, incluidas las tareas hijas."""
    marca = _contexto.set(replace(contexto_actual(), **campos))
    try:
        yield
    finally:
        _contexto.reset(marca)


def fijar_contexto(contexto: ContextoLlamada) -> None:
    """Fija el contexto para el resto de la tarea actual (generadores asíncronos, donde un bloque no es viable)."""
    _contexto.set(contexto)


@dataclass(frozen=True)
class Intento:
    """Un intento de llamada a un proveedor."""

    proveedor: str
    modelo: str
    numero: int
    resultado: Literal["ok", "error", "omitido"]
    duracion_ms: int = 0
    espera_ms: int = 0
    tipo_error: str | None = None
    estado_http: int | None = None
    mensaje: str | None = None
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))
    contexto: ContextoLlamada = field(default_factory=contexto_actual)


Observador = Callable[[Intento], None]
_observadores: list[Observador] = []


@contextmanager
def observar(observador: Observador) -> Iterator[None]:
    """Entrega cada intento al observador mientras dure el bloque."""
    _observadores.append(observador)
    try:
        yield
    finally:
        _observadores.remove(observador)


def _emitir(intento: Intento) -> None:
    for observador in _observadores:
        observador(intento)


# ------------------------------------------------------------------ ejecución
async def llamar[T](proveedor: str, modelo: str, fn: Callable[[], Awaitable[T]], *, tokens: Callable[[T], Tokens] | None = None) -> T:
    """Llama a un proveedor con reintentos y circuito. Lanza ``ErrorProveedor`` si no obtiene respuesta."""
    politica, interruptor = _politica, circuito(proveedor)
    if not interruptor.permitir():
        error = ErrorProveedor(TipoError.CIRCUITO_ABIERTO, proveedor, modelo, intentos=0, causa=interruptor.causa)
        _emitir(Intento(proveedor, modelo, 0, "omitido", tipo_error=error.tipo.value, mensaje=descripcion(error.tipo)))
        raise error
    numero = 0
    while True:
        numero += 1
        inicio = time.perf_counter()
        try:
            resultado = await fn()
        except Exception as exc:
            error = clasificar_error(exc, proveedor, modelo, espera_maxima=politica.espera_maxima_s)
            error.intentos = numero
            interruptor.registrar_fallo(error)
            reintentar = error.reintentable and numero < politica.intentos_maximos and interruptor.permitir()
            espera = politica.espera(numero, error.espera_sugerida) if reintentar else 0.0
            _emitir(_intento_fallido(error, numero, inicio, espera))
            log.warning(
                "Falló la llamada al proveedor",
                extra={"proveedor": proveedor, "modelo": modelo, "intento": numero, "tipo_error": error.tipo.value, "reintenta": reintentar},
            )
            if not reintentar:
                raise error from exc
            await asyncio.sleep(espera)
        else:
            interruptor.registrar_exito()
            entrada, salida = tokens(resultado) if tokens else (None, None)
            _emitir(Intento(proveedor, modelo, numero, "ok", duracion_ms=_ms(inicio), tokens_entrada=entrada, tokens_salida=salida))
            return resultado


def _intento_fallido(error: ErrorProveedor, numero: int, inicio: float, espera: float) -> Intento:
    return Intento(
        error.proveedor,
        error.modelo,
        numero,
        "error",
        duracion_ms=_ms(inicio),
        espera_ms=int(espera * 1000),
        tipo_error=error.tipo.value,
        estado_http=error.estado_http,
        mensaje=(error.detalle or descripcion(error.tipo))[:300],
    )


def _ms(inicio: float) -> int:
    return int((time.perf_counter() - inicio) * 1000)


@dataclass(frozen=True)
class Paso[T]:
    """Un proveedor de la cadena de respaldo."""

    proveedor: str
    modelo: str
    fn: Callable[[], Awaitable[T]]
    tokens: Callable[[T], Tokens] | None = None


@dataclass(frozen=True)
class RespuestaCadena[T]:
    """Respuesta del primer proveedor que funcionó y los errores de los anteriores."""

    valor: T
    proveedor: str
    modelo: str
    errores: list[ErrorProveedor]

    @property
    def respaldo(self) -> bool:
        return bool(self.errores)


async def con_respaldo[T](operacion: str, pasos: Sequence[Paso[T]]) -> RespuestaCadena[T]:
    """Prueba cada proveedor en orden, con sus reintentos, hasta que uno responda."""
    errores: list[ErrorProveedor] = []
    with en_contexto(operacion=operacion):
        for paso in pasos:
            try:
                valor = await llamar(paso.proveedor, paso.modelo, paso.fn, tokens=paso.tokens)
            except ErrorProveedor as error:
                errores.append(error)
            else:
                return RespuestaCadena(valor, paso.proveedor, paso.modelo, errores)
    raise SinProveedorDisponible(operacion, errores)
