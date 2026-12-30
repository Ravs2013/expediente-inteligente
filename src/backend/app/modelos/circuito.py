"""Interruptor de circuito por proveedor.

Tras varios fallos seguidos, o uno grave como una clave inválida, el circuito se abre y las llamadas van directo al
respaldo durante la pausa. Después se deja pasar una llamada de prueba (semiabierto); si responde, se cierra.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from .errores import DE_LA_SOLICITUD, GRAVES, ErrorProveedor, TipoError

log = logging.getLogger("expediente.modelos.circuito")

FACTOR_ERROR_GRAVE = 3
PAUSA_MAXIMA_S = 3600.0


class EstadoCircuito(StrEnum):
    CERRADO = "cerrado"
    ABIERTO = "abierto"
    SEMIABIERTO = "semiabierto"


class Circuito:
    def __init__(self, proveedor: str, umbral: int = 5, enfriamiento_s: float = 120.0) -> None:
        self.proveedor = proveedor
        self.umbral = umbral
        self.enfriamiento_s = enfriamiento_s
        self.estado = EstadoCircuito.CERRADO
        self.fallos_seguidos = 0
        self.causa: TipoError | None = None
        self.ultimo_error: dict[str, Any] | None = None
        self.ultimo_exito: str | None = None
        self._abierto_hasta = 0.0

    def permitir(self) -> bool:
        """``True`` si se puede llamar al proveedor. Al terminar la pausa pasa a semiabierto."""
        if self.estado is EstadoCircuito.ABIERTO and time.monotonic() >= self._abierto_hasta:
            self.estado = EstadoCircuito.SEMIABIERTO
        return self.estado is not EstadoCircuito.ABIERTO

    def registrar_exito(self) -> None:
        if self.estado is not EstadoCircuito.CERRADO:
            log.info("Circuito cerrado: el proveedor se recuperó", extra={"proveedor": self.proveedor})
        self.estado = EstadoCircuito.CERRADO
        self.fallos_seguidos = 0
        self.ultimo_exito = datetime.now(UTC).isoformat()

    def registrar_fallo(self, error: ErrorProveedor) -> None:
        self.ultimo_error = {**error.como_dict(), "ts": datetime.now(UTC).isoformat()}
        if error.tipo in DE_LA_SOLICITUD:
            return
        self.fallos_seguidos += 1
        if self.estado is EstadoCircuito.SEMIABIERTO or error.tipo in GRAVES or self.fallos_seguidos >= self.umbral:
            self._abrir(error)

    def _abrir(self, error: ErrorProveedor) -> None:
        pausa = self.enfriamiento_s * (FACTOR_ERROR_GRAVE if error.tipo in GRAVES else 1)
        pausa = max(pausa, min(error.espera_sugerida or 0.0, PAUSA_MAXIMA_S))
        self.estado, self.causa = EstadoCircuito.ABIERTO, error.tipo
        self._abierto_hasta = time.monotonic() + pausa
        log.warning("Circuito abierto", extra={"proveedor": self.proveedor, "tipo_error": error.tipo.value, "segundos": round(pausa)})

    def como_dict(self) -> dict[str, Any]:
        restante = 0.0 if self.permitir() else max(0.0, self._abierto_hasta - time.monotonic())
        return {
            "proveedor": self.proveedor,
            "estado": self.estado.value,
            "fallos_seguidos": self.fallos_seguidos,
            "segundos_para_reintentar": round(restante),
            "ultimo_error": self.ultimo_error,
            "ultimo_exito": self.ultimo_exito,
        }
