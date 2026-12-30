"""Límite de solicitudes con ventana deslizante, en memoria y por réplica."""

from __future__ import annotations

import time
from collections import deque


class VentanaDeslizante:
    """Cuenta eventos por clave durante los últimos ``ventana_s`` segundos."""

    def __init__(self, maximo: int, ventana_s: float = 60.0) -> None:
        self.maximo = maximo
        self.ventana_s = ventana_s
        self._eventos: dict[str, deque[float]] = {}

    def agotada(self, clave: str) -> bool:
        """``True`` si la clave ya alcanzó el máximo de eventos de la ventana."""
        self._descartar_vencidos()
        return len(self._eventos.get(clave, ())) >= self.maximo

    def registrar(self, clave: str) -> None:
        self._eventos.setdefault(clave, deque()).append(time.monotonic())

    def permitir(self, clave: str) -> bool:
        """Registra un evento si queda espacio en la ventana; ``False`` si se alcanzó el máximo."""
        if self.agotada(clave):
            return False
        self.registrar(clave)
        return True

    def _descartar_vencidos(self) -> None:
        """Quita los eventos fuera de la ventana y las claves que quedan sin eventos, para que la memoria no crezca."""
        limite = time.monotonic() - self.ventana_s
        for clave, eventos in list(self._eventos.items()):
            while eventos and eventos[0] < limite:
                eventos.popleft()
            if not eventos:
                del self._eventos[clave]
