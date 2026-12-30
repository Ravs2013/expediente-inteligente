"""Límite de solicitudes con ventana deslizante."""

from __future__ import annotations

import pytest
from app import limites


@pytest.fixture
def reloj(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Hora actual, que cada prueba adelanta."""
    actual = [100.0]
    monkeypatch.setattr(limites.time, "monotonic", lambda: actual[0])
    return actual


def test_admite_hasta_el_maximo_y_vuelve_a_admitir_cuando_la_ventana_avanza(reloj: list[float]):
    limite = limites.VentanaDeslizante(2, ventana_s=60)
    assert [limite.permitir("ana") for _ in range(3)] == [True, True, False]
    assert limite.permitir("luis")
    reloj[0] += 61
    assert limite.permitir("ana")


def test_no_conserva_las_claves_sin_eventos_vigentes(reloj: list[float]):
    limite = limites.VentanaDeslizante(5, ventana_s=60)
    for direccion in range(100):
        limite.registrar(f"10.0.0.{direccion}")
    reloj[0] += 61
    assert not limite.agotada("10.0.0.1")
    assert limite._eventos == {}
