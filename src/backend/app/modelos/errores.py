"""Errores tipados de los proveedores de modelos.

Cada excepción de un cliente HTTP o SDK se convierte en un ``ErrorProveedor`` con un ``TipoError``. El tipo decide si vale
la pena reintentar, si se abre el circuito del proveedor y qué sugerencia ve el usuario; también se guarda con cada
intento para el análisis en Power BI.
"""

from __future__ import annotations

import email.utils
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import httpx
import openai


class TipoError(StrEnum):
    AUTENTICACION = "autenticacion"
    PERMISO = "permiso"
    CUOTA = "cuota"
    CUOTA_AGOTADA = "cuota_agotada"
    SERVIDOR = "servidor"
    TIEMPO_AGOTADO = "tiempo_agotado"
    RED = "red"
    SOLICITUD_INVALIDA = "solicitud_invalida"
    DEMASIADO_GRANDE = "demasiado_grande"
    MODELO_NO_DISPONIBLE = "modelo_no_disponible"
    CONTENIDO_BLOQUEADO = "contenido_bloqueado"
    RESPUESTA_INVALIDA = "respuesta_invalida"
    CIRCUITO_ABIERTO = "circuito_abierto"
    SIN_CLAVE = "sin_clave"
    DESCONOCIDO = "desconocido"


REINTENTABLES = frozenset({TipoError.CUOTA, TipoError.SERVIDOR, TipoError.TIEMPO_AGOTADO, TipoError.RED, TipoError.RESPUESTA_INVALIDA})
"""Pueden resolverse repitiendo la llamada al mismo proveedor."""

GRAVES = frozenset({TipoError.AUTENTICACION, TipoError.PERMISO, TipoError.CUOTA_AGOTADA})
"""El proveedor no responderá pronto: abren el circuito de inmediato."""

DE_LA_SOLICITUD = frozenset({TipoError.SOLICITUD_INVALIDA, TipoError.DEMASIADO_GRANDE, TipoError.CONTENIDO_BLOQUEADO, TipoError.RESPUESTA_INVALIDA})
"""Se deben al contenido enviado, no al estado del proveedor: no cuentan para el circuito."""

# tipo -> (descripción, sugerencia)
_TEXTOS: dict[TipoError, tuple[str, str]] = {
    TipoError.AUTENTICACION: (
        "La clave del proveedor es inválida o fue revocada.",
        "Actualiza el secreto en Key Vault y reinicia la revisión del Container App.",
    ),
    TipoError.PERMISO: (
        "La clave no tiene permiso para usar el modelo.",
        "Revisa las restricciones de la clave en la consola del proveedor.",
    ),
    TipoError.CUOTA: (
        "El proveedor limitó la cantidad de solicitudes por minuto.",
        "Se reintenta automáticamente con espera creciente.",
    ),
    TipoError.CUOTA_AGOTADA: (
        "Se agotó la cuota del proveedor para el periodo actual.",
        "Espera a que se renueve la cuota o usa una clave con más capacidad.",
    ),
    TipoError.SERVIDOR: (
        "El proveedor respondió con un error interno o está sobrecargado.",
        "Se reintenta automáticamente; si persiste, responde el proveedor de respaldo.",
    ),
    TipoError.TIEMPO_AGOTADO: (
        "El proveedor no respondió dentro del tiempo máximo.",
        "Se reintenta automáticamente; un documento muy largo puede requerir más tiempo.",
    ),
    TipoError.RED: (
        "No se pudo conectar con el proveedor.",
        "Se reintenta automáticamente; revisa la salida a internet del entorno.",
    ),
    TipoError.SOLICITUD_INVALIDA: (
        "El proveedor rechazó la solicitud por su formato.",
        "Revisa la versión del modelo y el esquema de salida configurado.",
    ),
    TipoError.DEMASIADO_GRANDE: (
        "El documento o el contexto supera el límite del modelo.",
        "Divide el documento o reduce el número de páginas.",
    ),
    TipoError.MODELO_NO_DISPONIBLE: (
        "El modelo configurado no existe o ya no está disponible.",
        "Cambia el modelo configurado (variables MODELO_*) por uno vigente.",
    ),
    TipoError.CONTENIDO_BLOQUEADO: (
        "El filtro de seguridad del proveedor bloqueó el contenido.",
        "El documento pasa al proveedor de respaldo o a revisión manual.",
    ),
    TipoError.RESPUESTA_INVALIDA: (
        "La respuesta del modelo no tenía el formato esperado.",
        "Se reintenta automáticamente; si persiste, responde el proveedor de respaldo.",
    ),
    TipoError.CIRCUITO_ABIERTO: (
        "El proveedor falló varias veces seguidas y está en pausa.",
        "Responde el respaldo; el proveedor principal se prueba de nuevo al terminar la pausa.",
    ),
    TipoError.SIN_CLAVE: (
        "No hay clave configurada para el proveedor.",
        "Configura GEMINI_API_KEY o GROQ_API_KEY.",
    ),
    TipoError.DESCONOCIDO: (
        "Error no clasificado del proveedor.",
        "Revisa los registros del servicio en Application Insights.",
    ),
}


def descripcion(tipo: TipoError) -> str:
    return _TEXTOS[tipo][0]


def sugerencia(tipo: TipoError) -> str:
    return _TEXTOS[tipo][1]


class ErrorProveedor(RuntimeError):
    """Error clasificado de una llamada a un proveedor."""

    def __init__(
        self,
        tipo: TipoError,
        proveedor: str,
        modelo: str,
        detalle: str = "",
        *,
        estado_http: int | None = None,
        espera_sugerida: float | None = None,
        intentos: int = 1,
        causa: TipoError | None = None,
    ) -> None:
        self.tipo = tipo
        self.causa = causa
        self.proveedor = proveedor
        self.modelo = modelo
        self.detalle = detalle.strip()[:500]
        self.estado_http = estado_http
        self.espera_sugerida = espera_sugerida
        self.intentos = intentos
        super().__init__(f"{proveedor}:{modelo} [{tipo}] {self.detalle or descripcion(tipo)}")

    @property
    def reintentable(self) -> bool:
        return self.tipo in REINTENTABLES

    @property
    def motivo(self) -> TipoError:
        """El problema de fondo: con el circuito abierto, el error que lo abrió."""
        return self.causa or self.tipo

    def como_dict(self) -> dict[str, Any]:
        return {
            "tipo": self.tipo.value,
            "proveedor": self.proveedor,
            "modelo": self.modelo,
            "mensaje": descripcion(self.tipo),
            "estado_http": self.estado_http,
            "intentos": self.intentos,
            "sugerencia": sugerencia(self.tipo),
        }


class SinProveedorDisponible(RuntimeError):
    """Todos los proveedores de la cadena fallaron."""

    def __init__(self, operacion: str, errores: Sequence[ErrorProveedor]) -> None:
        self.operacion = operacion
        self.errores = list(errores)
        resumen = "; ".join(f"{e.proveedor}: {e.tipo}" for e in self.errores) or "sin proveedores configurados"
        super().__init__(f"{operacion}: ningún proveedor respondió ({resumen})")

    @property
    def tipo(self) -> TipoError:
        return self.errores[-1].motivo if self.errores else TipoError.SIN_CLAVE

    @property
    def reintentable(self) -> bool:
        """Conviene reintentar más tarde: algún proveedor falló por una causa pasajera."""
        return any(e.motivo in REINTENTABLES for e in self.errores)


# ------------------------------------------------------------------ clasificación
_ESPERA_GEMINI = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')
_ESPERA_GROQ = re.compile(r"try again in (?:(\d+)m)?(\d+(?:\.\d+)?)s", re.IGNORECASE)
_CLAVE_INVALIDA = ("api_key_invalid", "api key not valid", "invalid api key")
_CUOTA_DIARIA = ("per day", "perday", "daily")
_SALIDA_INVALIDA = ("json_validate_failed", "tool_use_failed", "failed to generate json")
_CONTENIDO = ("safety", "blocked", "prohibited_content")
_TAMANO = ("context_length", "too large", "exceeds the maximum", "token count")

_POR_ESTADO: dict[int, TipoError] = {
    401: TipoError.AUTENTICACION,
    403: TipoError.PERMISO,
    404: TipoError.MODELO_NO_DISPONIBLE,
    408: TipoError.TIEMPO_AGOTADO,
    413: TipoError.DEMASIADO_GRANDE,
    499: TipoError.RED,
    504: TipoError.TIEMPO_AGOTADO,
}


def clasificar_error(exc: BaseException, proveedor: str, modelo: str, *, espera_maxima: float = 12.0) -> ErrorProveedor:
    """Convierte cualquier excepción de una llamada en un ``ErrorProveedor``."""
    if isinstance(exc, ErrorProveedor):
        return exc
    if isinstance(exc, TimeoutError | httpx.TimeoutException | openai.APITimeoutError):
        return ErrorProveedor(TipoError.TIEMPO_AGOTADO, proveedor, modelo, str(exc))
    if isinstance(exc, httpx.HTTPStatusError | openai.APIStatusError):
        respuesta = exc.response
        cuerpo = _cuerpo(respuesta)
        tipo, espera = _clasificar_estado(respuesta.status_code, f"{exc} {cuerpo}", respuesta.headers, espera_maxima)
        return ErrorProveedor(tipo, proveedor, modelo, cuerpo or str(exc), estado_http=respuesta.status_code, espera_sugerida=espera)
    if isinstance(exc, httpx.TransportError | ConnectionError | openai.APIConnectionError):
        return ErrorProveedor(TipoError.RED, proveedor, modelo, str(exc))
    return ErrorProveedor(TipoError.DESCONOCIDO, proveedor, modelo, f"{type(exc).__name__}: {exc}")


def _clasificar_estado(estado: int, texto: str, cabeceras: Mapping[str, str], espera_maxima: float) -> tuple[TipoError, float | None]:
    texto = texto.lower()
    if any(marca in texto for marca in _CLAVE_INVALIDA):
        return TipoError.AUTENTICACION, None
    if estado in _POR_ESTADO:
        return _POR_ESTADO[estado], None
    if estado == 429:
        espera = _espera_sugerida(cabeceras, texto)
        agotada = any(marca in texto for marca in _CUOTA_DIARIA) or (espera is not None and espera > espera_maxima)
        return (TipoError.CUOTA_AGOTADA if agotada else TipoError.CUOTA), espera
    if estado in (400, 422):
        for marcas, tipo in (
            (_SALIDA_INVALIDA, TipoError.RESPUESTA_INVALIDA),
            (_CONTENIDO, TipoError.CONTENIDO_BLOQUEADO),
            (_TAMANO, TipoError.DEMASIADO_GRANDE),
        ):
            if any(marca in texto for marca in marcas):
                return tipo, None
        return TipoError.SOLICITUD_INVALIDA, None
    if estado >= 500:
        return TipoError.SERVIDOR, _espera_sugerida(cabeceras, texto)
    return TipoError.DESCONOCIDO, None


def _espera_sugerida(cabeceras: Mapping[str, str], texto: str) -> float | None:
    """Segundos que pide esperar el proveedor: ``Retry-After``, ``retryDelay`` de Gemini o el mensaje de Groq."""
    if valor := cabeceras.get("retry-after"):
        try:
            return max(0.0, float(valor))
        except ValueError:
            pass
        try:
            fecha = email.utils.parsedate_to_datetime(valor)
        except ValueError:
            return None
        return max(0.0, (fecha - datetime.now(fecha.tzinfo or UTC)).total_seconds())
    if m := _ESPERA_GEMINI.search(texto.replace("retrydelay", "retryDelay")):
        return float(m[1])
    if m := _ESPERA_GROQ.search(texto):
        return float(m[1] or 0) * 60 + float(m[2])
    return None


def _cuerpo(respuesta: Any) -> str:
    """Cuerpo de la respuesta de error, o vacío si llegó por streaming y no se leyó."""
    try:
        return str(respuesta.text)
    except RuntimeError:  # ResponseNotRead y similares
        return ""
