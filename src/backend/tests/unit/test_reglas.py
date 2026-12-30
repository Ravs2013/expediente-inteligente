"""Reglas y recomendación sobre los expedientes de prueba."""

from __future__ import annotations

from datetime import date

import pytest
from app.expedientes.dominio import TIPOS, Estado, Resultado
from app.expedientes.reglas import Decision, DocumentoEvaluable, GrupoReglas, Solicitud, decidir, evaluar
from app.expedientes.reglas.modelo import todas
from app.expedientes.valores import sumar_dias_habiles

from tests.documentos import CLAVES, Caso, crear_caso

HOY = date(2026, 12, 18)
NUMERO = "EXP-2026-000103"


def _evaluar(caso: Caso) -> tuple[list[GrupoReglas], Decision]:
    solicitud = Solicitud.desde_dict({**caso.solicitud, "proceso": caso.proceso, "cliente": caso.cliente, "dni": caso.dni})
    documentos = [
        DocumentoEvaluable(f"D{i}", d.esperado["tipo"], d.esperado.get("campos", {})) for i, d in enumerate(caso.documentos) if d.esperado is not None
    ]
    grupos = evaluar(solicitud, documentos, HOY)
    return grupos, decidir(solicitud, documentos, grupos, HOY, NUMERO)


@pytest.mark.parametrize("clave", [c for c in CLAVES if c != "archivos-no-procesables"])
def test_cada_caso_llega_al_estado_esperado(clave):
    caso = crear_caso(clave, HOY)
    _, decision = _evaluar(caso)
    assert decision.estado == caso.estado
    if decision.estado is Estado.OBSERVADO:
        assert decision.mensaje_texto, "un expediente observado siempre prepara el mensaje al cliente"
    if decision.estado is Estado.LISTO:
        assert decision.resultado is Resultado.DIRECTO


def test_una_boleta_alterada_explica_la_diferencia():
    grupos, decision = _evaluar(crear_caso("boleta-alterada", HOY))
    cuadre = next(r for r in todas(grupos) if r.id == "cuadre" and r.estado == "falla")
    assert "diferencia S/ 2,000.00" in cuadre.detalle
    assert "alteración" in cuadre.detalle
    assert decision.titulo == "Observado: inconsistencias en la boleta"


def test_el_reclamo_lleva_vencimiento_legal_y_acuse():
    _, decision = _evaluar(crear_caso("reclamo-cargos", HOY))
    assert decision.vencimiento == sumar_dias_habiles(date(2026, 12, 14), 15)
    assert decision.mensaje_texto is not None
    assert "R-2026-000103" in decision.mensaje_texto


def test_los_meses_que_se_piden_cruzan_el_cambio_de_anio():
    caso = crear_caso("independiente-un-recibo", date(2027, 1, 20))
    solicitud = Solicitud.desde_dict({**caso.solicitud, "proceso": caso.proceso, "cliente": caso.cliente, "dni": caso.dni})
    documentos = [DocumentoEvaluable("D1", "recibo_honorarios", caso.documentos[0].esperado["campos"])]
    decision = decidir(solicitud, documentos, evaluar(solicitud, documentos, date(2027, 1, 20)), date(2027, 1, 20), NUMERO)
    assert "octubre, noviembre y diciembre de 2026" in (decision.mensaje_texto or "")


def test_un_campo_corregido_tiene_confianza_total():
    documento = DocumentoEvaluable("D1", "poliza_seguro", {"firmas_presentes": {"valor": True, "confianza": 0.7, "corregido": True}})
    assert documento.confianza("firmas_presentes") == 1.0
    assert documento.por_revisar(0.9) == []


def test_un_campo_sin_valor_pasa_a_revision():
    caso = crear_caso("compra-deuda-completa", HOY)
    caso.documentos[0].esperado["campos"]["cargo"] = {"valor": None, "confianza": 0.5}
    grupos, decision = _evaluar(caso)
    assert decision.estado is Estado.EN_REVISION
    assert any(r.id == "confianza" and "Cargo" in r.detalle for r in todas(grupos))


def test_todos_los_tipos_de_documento_tienen_reglas():
    from app.expedientes.reglas.evaluacion import REGLAS_POR_TIPO

    assert set(REGLAS_POR_TIPO) == set(TIPOS)
