"""Recorrido de los expedientes: recepción, cola, procesador, correcciones y decisión."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from app.db.conexion import Pool
from app.expedientes.dominio import EN_PIPELINE, Estado
from app.expedientes.procesador import Procesador
from app.expedientes.recepcion import Archivo, NuevoExpediente, SolicitudInvalida
from app.expedientes.servicio import NoEncontrado, OperacionInvalida, ServicioExpedientes
from app.expedientes.valores import hoy_lima
from app.modelos.resiliencia import Politica, configurar
from azure.core.exceptions import AzureError

from tests.dobles import ANALISTA, SUPERVISOR
from tests.documentos import CLAVES, crear_caso

from .acciones import atender_siguiente, ingresar, interrumpir_cola, procesar
from .proveedores import LectorDePruebas

SIN_SERVICIO = httpx.Response(503, text="model overloaded")
CLAVE_RECHAZADA = httpx.Response(401, text="invalid api key")


async def _mensajes(servicio: ServicioExpedientes, numero: str) -> list[str]:
    return [e["mensaje"] for e in await servicio.repo.eventos_desde(numero, 0)]


# ------------------------------------------------------------------ recorrido completo
@pytest.mark.parametrize("clave", CLAVES)
async def test_cada_caso_llega_al_estado_esperado(servicio: ServicioExpedientes, clave: str):
    expediente = await procesar(servicio, clave)
    assert expediente["estado"] == crear_caso(clave, hoy_lima()).estado
    assert expediente["procesado_en"] is not None
    assert expediente["decision"]["titulo"]
    assert await servicio.cola.longitud() == 0


async def test_el_expediente_guarda_la_traza_de_cada_etapa(servicio: ServicioExpedientes):
    expediente = await procesar(servicio, "compra-deuda-completa")
    assert expediente["id"] == f"EXP-{hoy_lima().year}-000001"
    assert [e["etapa"] for e in expediente["etapas"]] == ["recepcion", "clasificacion", "extraccion", "validacion", "decision", "registro"]
    assert {d["proveedor"] for d in expediente["documentos"]} == {"gemini"}
    assert expediente["ahorro_mensual"] > 0
    assert expediente["tipo_ingreso"] == "Dependiente"
    campo = expediente["documentos"][0]["campos"]["neto"]
    assert campo["evidencia"]
    assert campo["pagina"] == 1


async def test_el_procesador_atiende_la_cola_hasta_que_lo_detienen(servicio: ServicioExpedientes):
    numeros = [await ingresar(servicio, clave) for clave in ("compra-deuda-completa", "reclamo-cargos", "boletas-escaneadas")]
    detener = asyncio.Event()
    tarea = asyncio.create_task(Procesador(servicio).ejecutar(detener))
    async with asyncio.timeout(60):
        while any(e["estado"] in EN_PIPELINE for e in await servicio.repo.listar()):  # noqa: ASYNC110 - el estado está en la base
            await asyncio.sleep(0.05)
    detener.set()
    await tarea
    assert {e["id"] for e in await servicio.repo.listar()} == set(numeros)
    assert await servicio.cola.longitud() == 0


# ------------------------------------------------------------------ fallos de los proveedores
async def test_si_gemini_falla_el_expediente_lo_lee_groq(servicio: ServicioExpedientes, lector: LectorDePruebas, pool: Pool):
    lector.fallas["gemini"] = SIN_SERVICIO
    expediente = await procesar(servicio, "endoso-equivalente")
    assert expediente["estado"] == Estado.LISTO
    assert expediente["documentos"][0]["proveedor"] == "groq"
    assert any("Leído con Groq, porque Gemini falló tras 3 intentos" in m for m in await _mensajes(servicio, expediente["id"]))
    async with pool.connection() as conn:
        etapas = await (await conn.execute("""SELECT "Etapa", "Proveedor" FROM bi.etapas WHERE "Respaldo" ORDER BY "ID etapa" """)).fetchall()
    assert [tuple(e.values()) for e in etapas] == [("Clasificación", "Groq"), ("Extracción", "Groq")]


async def test_un_error_pasajero_se_reintenta_y_termina_en_la_cola_de_no_procesados(servicio: ServicioExpedientes, lector: LectorDePruebas):
    lector.fallas = {"gemini": SIN_SERVICIO, "groq": SIN_SERVICIO}
    numero = await ingresar(servicio, "reclamo-cargos")
    [mensaje] = await servicio.cola.recibir(1, 60)
    procesador = Procesador(servicio)

    await procesador.atender(mensaje)
    expediente = await servicio.detalle(numero)
    assert expediente["estado"] == Estado.RECIBIDO
    assert (await _mensajes(servicio, numero))[-1] == "Reintento automático en 20 s (2 intentos restantes)."

    mensaje.entregas = servicio.settings.procesador_max_entregas
    await procesador.atender(mensaje)
    expediente = await servicio.detalle(numero)
    assert expediente["estado"] == Estado.ERROR
    assert expediente["error"]["reintentable"] is True
    assert "se agotaron los reintentos" in (await _mensajes(servicio, numero))[-1]


async def test_un_expediente_en_error_se_puede_reintentar(servicio: ServicioExpedientes, lector: LectorDePruebas):
    lector.fallas = {"gemini": CLAVE_RECHAZADA, "groq": CLAVE_RECHAZADA}
    numero = await ingresar(servicio, "reclamo-cargos")
    await atender_siguiente(servicio)
    expediente = await servicio.detalle(numero)
    assert (expediente["estado"], expediente["error"]["tipo"]) == (Estado.ERROR, "autenticacion")
    assert expediente["error"]["sugerencia"]

    lector.fallas = {}
    configurar(Politica(espera_inicial_s=0))  # cierra los circuitos que abrió el rechazo de la clave
    await servicio.reintentar(numero, ANALISTA)
    await atender_siguiente(servicio)
    assert (await servicio.detalle(numero))["estado"] == Estado.DERIVADO
    with pytest.raises(OperacionInvalida):
        await servicio.reintentar(numero, ANALISTA)


async def test_si_la_cola_no_responde_el_expediente_conserva_su_estado(servicio: ServicioExpedientes, lector: LectorDePruebas, monkeypatch: pytest.MonkeyPatch):
    lector.fallas = {"gemini": CLAVE_RECHAZADA, "groq": CLAVE_RECHAZADA}
    numero = await ingresar(servicio, "reclamo-cargos")
    await atender_siguiente(servicio)
    interrumpir_cola(monkeypatch, servicio.cola)
    with pytest.raises(AzureError):
        await servicio.reintentar(numero, ANALISTA)
    assert (await servicio.detalle(numero))["estado"] == Estado.ERROR


async def test_un_mensaje_que_no_es_un_expediente_se_descarta(servicio: ServicioExpedientes):
    await servicio.cola.enviar({"expediente_id": "'; DROP TABLE exp.expedientes; --"})
    await atender_siguiente(servicio)
    assert await servicio.cola.longitud() == 0


# ------------------------------------------------------------------ trabajo del analista
async def test_corregir_un_campo_recalcula_la_recomendacion(servicio: ServicioExpedientes):
    expediente = await procesar(servicio, "boletas-escaneadas")
    assert expediente["estado"] == Estado.EN_REVISION
    for documento in expediente["documentos"]:
        for clave, campo in documento["campos"].items():
            if (campo["confianza"] or 0) < 0.9:
                await servicio.corregir_campo(documento["id"], clave, campo["valor"], "Verificado en el original", ANALISTA)
    corregido = await servicio.detalle(expediente["id"])
    assert corregido["estado"] == Estado.LISTO
    assert any("Ana Analista corrigió" in m for m in await _mensajes(servicio, expediente["id"]))
    assert "corregir_campo" in {a["accion"] for a in corregido["acciones"]}
    with pytest.raises(NoEncontrado):
        await servicio.corregir_campo(corregido["documentos"][0]["id"], "inexistente", 1, None, ANALISTA)


async def test_un_documento_no_reconocido_se_clasifica_a_mano(servicio: ServicioExpedientes):
    expediente = await procesar(servicio, "documento-no-reconocido")
    documento = next(d for d in expediente["documentos"] if d["estado"] == "no_reconocido")
    await servicio.reclasificar(documento["id"], "reclamo", ANALISTA)
    actual = await servicio.detalle(expediente["id"])
    assert actual["estado"] == Estado.RECIBIDO
    reclasificado = next(d for d in actual["documentos"] if d["id"] == documento["id"])
    assert (reclasificado["tipo"], reclasificado["tipo_corregido"], reclasificado["estado"]) == ("reclamo", True, "clasificado")
    assert await servicio.cola.longitud() == 1


async def test_decidir_cierra_el_expediente_y_solo_se_puede_reabrir(servicio: ServicioExpedientes, pool: Pool):
    numero = (await procesar(servicio, "compra-deuda-completa"))["id"]
    await servicio.decidir(numero, "enviar_evaluacion", "Conforme", 90, ANALISTA)
    cerrado = await servicio.detalle(numero)
    assert (cerrado["estado"], cerrado["decidido_por"], float(cerrado["minutos_revision"])) == (Estado.CERRADO, "Ana Analista", 1.5)
    with pytest.raises(OperacionInvalida):
        await servicio.decidir(numero, "enviar_evaluacion", None, 0, ANALISTA)
    async with pool.connection() as conn:
        fila = await (await conn.execute("""SELECT "Estado", "Resultado", "Dentro de SLA", "Re-trabajo" FROM bi.expedientes""")).fetchone()
    assert fila == {"Estado": "Cerrado", "Resultado": "Directo", "Dentro de SLA": True, "Re-trabajo": False}

    await servicio.reabrir(numero, SUPERVISOR)
    assert (await servicio.detalle(numero))["estado"] == Estado.LISTO
    with pytest.raises(OperacionInvalida):
        await servicio.reabrir(numero, SUPERVISOR)


async def test_los_indicadores_resumen_la_operacion(servicio: ServicioExpedientes):
    for clave in ("compra-deuda-completa", "boleta-alterada"):
        await procesar(servicio, clave)
    resumen = await servicio.repo.resumen()
    assert resumen["por_estado"] == {"listo": 1, "observado": 1}
    assert (resumen["operacion"]["procesados"], resumen["operacion"]["directos"]) == (2, 1)
    indicadores = await servicio.repo.indicadores(30)
    assert sum(p["expedientes"] for p in indicadores["procesos"]) == 2
    assert [e["etapa"] for e in indicadores["etapas"]] == ["Recepción", "Clasificación", "Extracción", "Validación", "Decisión", "Registro"]
    assert indicadores["motivos"][0]["expedientes"] == 1


# ------------------------------------------------------------------ recepción y almacenamiento
@pytest.mark.parametrize(
    ("cambios", "mensaje"),
    [
        ({"proceso": "hipoteca"}, "Proceso desconocido"),
        ({"archivos": []}, "al menos un documento"),
        ({"archivos": [Archivo("a.pdf", b"%PDF")] * 9}, "máximo es de 8"),
        ({"archivos": [Archivo("a.pdf", b"x" * (15 * 1024 * 1024 + 1))]}, "supera el máximo"),
        ({"dni": "1234"}, "8 dígitos"),
    ],
)
async def test_una_solicitud_invalida_no_crea_el_expediente(servicio: ServicioExpedientes, cambios: dict[str, Any], mensaje: str):
    valida: dict[str, Any] = {"proceso": "reclamo", "archivos": [Archivo("a.pdf", b"%PDF")]}
    with pytest.raises(SolicitudInvalida, match=mensaje):
        await servicio.crear(NuevoExpediente(**{**valida, **cambios}), ANALISTA)
    assert await servicio.repo.listar() == []


async def test_los_mensajes_se_ocultan_mientras_se_procesan(servicio: ServicioExpedientes):
    cola = servicio.cola
    await cola.enviar({"expediente_id": "EXP-2026-000001"})
    [mensaje] = await cola.recibir(5, 60)
    assert mensaje.contenido == {"expediente_id": "EXP-2026-000001"}
    assert await cola.recibir(5, 60) == []
    await cola.posponer(mensaje, 0)
    [otra_vez] = await cola.recibir(5, 60)
    assert otra_vez.entregas == 2
    await cola.eliminar(otra_vez)
    assert await cola.longitud() == 0
