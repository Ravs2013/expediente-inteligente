"""Conversaciones del asistente en PostgreSQL: memoria, propiedad, registro, evaluación y retención."""

from __future__ import annotations

import pytest
from app.asistente.graph.schemas import GroundednessVerdict, RouteDecision, ScoreVerdict
from app.asistente.repositorio import ConversacionesPostgres
from app.asistente.servicio import ServicioChat
from app.config import Settings
from app.db.conexion import Pool
from app.prompting import cargar_catalogo
from app.tareas import retencion
from app.tareas.evaluacion import Evaluador
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from tests.dobles import ANALISTA, AUDITOR, Asistente, SalidaFija

RUTA = RouteDecision(intent="indicadores", standalone_question="¿Cuántos expedientes hay?")


@pytest.fixture
async def chat(pool: Pool) -> ServicioChat:
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()
    return ServicioChat(Asistente(RUTA, evaluacion_muestra=1).deps, ConversacionesPostgres(pool), checkpointer, sal="sal")


async def test_la_memoria_y_el_registro_quedan_en_la_base(chat: ServicioChat, pool: Pool):
    primero = await chat.responder_completo(ANALISTA, "¿Cuántos hay? Mi DNI es 46218739")
    hilo = primero["thread_id"]
    await chat.responder_completo(ANALISTA, "¿Y ayer?", hilo)
    assert len(await chat.historial(ANALISTA, hilo) or []) == 4
    assert await chat.historial(AUDITOR, hilo) is None
    assert await chat.valorar(ANALISTA, primero["turn_id"], -1, "Le faltó detalle")
    assert await chat.valorar(ANALISTA, primero["turn_id"], 1, None)  # la última valoración reemplaza a la anterior

    async with pool.connection() as conn:
        turnos = await (await conn.execute("""SELECT "Rol", "Intención", "Citas", "Bloqueado" FROM bi.turnos""")).fetchall()
        valoraciones = await (await conn.execute("SELECT * FROM bi.valoraciones")).fetchall()
        herramientas = await (await conn.execute("""SELECT DISTINCT "Herramienta", "Estado" FROM bi.herramientas""")).fetchall()
        preguntas = await (await conn.execute("SELECT pregunta FROM asistente.turnos ORDER BY creado_en")).fetchall()
    assert turnos == [{"Rol": "Analista", "Intención": "Indicadores", "Citas": 1, "Bloqueado": False}] * 2
    assert valoraciones == [{"ID turno": primero["turn_id"], "Valor": 1, "Con comentario": False}]
    assert herramientas == [{"Herramienta": "estadisticas_expedientes", "Estado": "Correcta"}]
    assert "46218739" not in preguntas[0]["pregunta"]


async def test_la_evaluacion_en_linea_llega_a_las_vistas(chat: ServicioChat, pool: Pool):
    await chat.responder_completo(ANALISTA, "¿Cuántos hay?")
    evaluador = Evaluador(SalidaFija(GroundednessVerdict(grounded=True, score=5)), SalidaFija(ScoreVerdict(score=4, reason="Responde.")), cargar_catalogo())
    repo = ConversacionesPostgres(pool)
    assert await evaluador.calificar_pendientes(repo, 10) == 1
    assert await evaluador.calificar_pendientes(repo, 10) == 0
    async with pool.connection() as conn:
        fila = await (await conn.execute("""SELECT "Fundamentación", "Relevancia", "Fundamentada" FROM bi.turnos""")).fetchone()
    assert fila == {"Fundamentación": 5.0, "Relevancia": 4.0, "Fundamentada": True}


async def test_la_retencion_elimina_las_conversaciones_sin_actividad(chat: ServicioChat, pool: Pool, settings: Settings, monkeypatch: pytest.MonkeyPatch):
    antigua = (await chat.responder_completo(ANALISTA, "¿Cuántos hay?"))["thread_id"]
    reciente = (await chat.responder_completo(ANALISTA, "¿Cuántos hay?"))["thread_id"]
    async with pool.connection() as conn:
        await conn.execute("UPDATE asistente.hilos SET actualizado_en = now() - interval '91 days' WHERE hilo_id = %s", (antigua,))

    monkeypatch.setattr("app.arranque.get_settings", lambda: settings)
    assert await retencion.principal() == 1
    async with pool.connection() as conn:
        hilos = await (await conn.execute("SELECT hilo_id FROM asistente.hilos")).fetchall()
        checkpoints = await (await conn.execute("SELECT DISTINCT thread_id FROM checkpoints")).fetchall()
    assert [h["hilo_id"] for h in hilos] == [reciente]
    assert [c["thread_id"] for c in checkpoints] == [reciente]
