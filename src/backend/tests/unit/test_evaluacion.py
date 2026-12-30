"""Evaluación en línea de una muestra de turnos."""

from __future__ import annotations

from app.asistente.graph.schemas import GroundednessVerdict, ScoreVerdict
from app.asistente.repositorio import Turno
from app.prompting import cargar_catalogo
from app.tareas.evaluacion import Evaluador

from tests.dobles import ConversacionesEnMemoria, SalidaFija


def _turno(turno_id: str, contexto: list[dict[str, object]] | None) -> Turno:
    return Turno(turno_id, "hilo", "hash", "analista", "indicadores", "¿Cuántos hay?", "Hay 6 [1].", 900, "router@1", contexto=contexto)


async def test_se_califican_los_turnos_muestreados_y_un_fallo_no_detiene_el_lote():
    repo = ConversacionesEnMemoria()
    fuentes = [{"n": 1, "titulo": "Indicadores", "contenido": "6 expedientes"}]
    for turno in (_turno("t1", fuentes), _turno("t2", fuentes), _turno("t3", None)):
        await repo.guardar_turno(turno)
    fundamentacion = SalidaFija(RuntimeError("proveedor caído"), GroundednessVerdict(grounded=True, score=5))
    evaluador = Evaluador(fundamentacion, SalidaFija(ScoreVerdict(score=4, reason="Responde.")), cargar_catalogo())
    assert await evaluador.calificar_pendientes(repo, 10) == 1
    assert list(repo.evaluaciones) == ["t2"]
    puntajes = repo.evaluaciones["t2"]
    assert (puntajes["groundedness"], puntajes["relevance"], puntajes["citation"]) == (5, 4, 1)
    assert "6 expedientes" in fundamentacion.llamadas[0][0][1].content
