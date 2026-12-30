"""Interpretación de fechas, montos, RUC y días hábiles."""

from __future__ import annotations

from datetime import date

import pytest
from app.expedientes import valores as v


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("S/ 4,450.10", 4450.10), ("4.450,10", 4450.10), ("1,638", 1638.0), ("12,5", 12.5), (4450, 4450.0), (True, None), ("sin monto", None), (None, None)],
)
def test_montos(texto, esperado):
    assert v.a_numero(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("30/11/2026", date(2026, 11, 30)),
        ("2026-11-30", date(2026, 11, 30)),
        ("Noviembre 2026", date(2026, 11, 1)),
        ("SET 2026", date(2026, 9, 1)),
        ("setiembre 2026", date(2026, 9, 1)),
        ("Lima, martes 3 de marzo de 2026", date(2026, 3, 3)),
        ("31/02/2026", None),
        ("fecha ilegible", None),
    ],
)
def test_fechas(texto, esperado):
    assert v.a_fecha(texto) == esperado


def test_ruc_exige_prefijo_y_digito_verificador():
    assert v.ruc_valido("20601234573")
    assert not v.ruc_valido("20601234574")
    assert not v.ruc_valido("12345678901")


def test_dias_habiles_descuentan_feriados_y_semana_santa():
    assert v.sumar_dias_habiles(date(2026, 12, 7), 1) == date(2026, 12, 10)  # 8 y 9 de diciembre son feriados
    assert v.dias_habiles_entre(date(2026, 12, 4), date(2026, 12, 11)) == 3
    assert v.es_feriado(date(2026, 4, 2))
    assert v.es_feriado(date(2026, 4, 3))
    assert not v.es_feriado(date(2026, 4, 1))


def test_sumar_meses_ajusta_el_fin_de_mes():
    assert v.sumar_meses(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert v.sumar_meses(date(2026, 1, 15), -2) == date(2025, 11, 15)


def test_similitud_de_nombres_ignora_tildes_y_orden():
    assert v.similitud_nombres("Quispe Rojas, María", "MARIA QUISPE ROJAS") == 1.0
    assert v.similitud_nombres("Ana Torres", "Luis Ramos") == 0.0


def test_enmascarar_oculta_documentos_y_contactos():
    assert v.enmascarar("46218739") == "46****39"
    assert v.enmascarar("1234") == "****"
    assert v.enmascarar("ana.torres@example.com 999 000 111") == "an***@*** *** *** *11"
