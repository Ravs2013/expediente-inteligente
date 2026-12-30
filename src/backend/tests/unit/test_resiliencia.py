"""Clasificación de errores, reintentos, respaldo y circuito de los proveedores."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import httpx
import pytest
from app.modelos import resiliencia
from app.modelos.circuito import Circuito, EstadoCircuito
from app.modelos.errores import ErrorProveedor, SinProveedorDisponible, TipoError, clasificar_error
from app.modelos.resiliencia import Intento, Paso, Politica, con_respaldo, contexto_actual, en_contexto


def _error_http(estado: int, texto: str = "", cabeceras: dict[str, str] | None = None) -> httpx.HTTPStatusError:
    solicitud = httpx.Request("POST", "https://proveedor.test")
    respuesta = httpx.Response(estado, text=texto, headers=cabeceras, request=solicitud)
    return httpx.HTTPStatusError("error", request=solicitud, response=respuesta)


@pytest.fixture
def intentos() -> Iterator[list[Intento]]:
    """Política sin esperas y registro de los intentos."""
    resiliencia.configurar(Politica(espera_inicial_s=0, espera_maxima_s=0.01))
    registrados: list[Intento] = []
    with resiliencia.observar(registrados.append):
        yield registrados
    resiliencia.configurar(Politica())


def _falla(error: Exception):
    async def llamar() -> str:
        raise error

    return llamar


async def _responde() -> str:
    return "respuesta"


# ------------------------------------------------------------------ clasificación
@pytest.mark.parametrize(
    ("estado", "texto", "tipo", "reintentable"),
    [
        (429, '{"retryDelay": "3s"}', TipoError.CUOTA, True),
        (429, "Rate limit reached. Please try again in 2.5s", TipoError.CUOTA, True),
        (429, '{"retryDelay": "40s"}', TipoError.CUOTA_AGOTADA, False),
        (429, "Quota exceeded for requests per day", TipoError.CUOTA_AGOTADA, False),
        (503, "model overloaded", TipoError.SERVIDOR, True),
        (504, "", TipoError.TIEMPO_AGOTADO, True),
        (401, "", TipoError.AUTENTICACION, False),
        (400, "API key not valid. Please pass a valid API key.", TipoError.AUTENTICACION, False),
        (403, "", TipoError.PERMISO, False),
        (404, "models/x is not found", TipoError.MODELO_NO_DISPONIBLE, False),
        (413, "", TipoError.DEMASIADO_GRANDE, False),
        (400, "json_validate_failed", TipoError.RESPUESTA_INVALIDA, True),
        (400, "Invalid JSON payload received", TipoError.SOLICITUD_INVALIDA, False),
    ],
)
def test_clasificacion_por_estado_http(estado, texto, tipo, reintentable):
    error = clasificar_error(_error_http(estado, texto), "gemini", "m")
    assert (error.tipo, error.reintentable) == (tipo, reintentable)


def test_se_respeta_la_espera_sugerida():
    assert clasificar_error(_error_http(429, cabeceras={"retry-after": "7"}), "groq", "m").espera_sugerida == 7
    assert clasificar_error(_error_http(429, "try again in 1m2s"), "groq", "m", espera_maxima=90).espera_sugerida == 62


@pytest.mark.parametrize(
    ("excepcion", "tipo"),
    [(httpx.ConnectError("x"), TipoError.RED), (httpx.ReadTimeout("x"), TipoError.TIEMPO_AGOTADO), (ValueError("x"), TipoError.DESCONOCIDO)],
)
def test_clasificacion_de_red_y_errores_inesperados(excepcion, tipo):
    assert clasificar_error(excepcion, "groq", "m").tipo is tipo


# ------------------------------------------------------------------ reintentos y respaldo
async def test_tres_intentos_y_luego_responde_el_respaldo(intentos):
    respuesta = await con_respaldo("extraccion", [Paso("gemini", "g", _falla(_error_http(503))), Paso("groq", "q", _responde)])
    assert (respuesta.valor, respuesta.proveedor, respuesta.respaldo) == ("respuesta", "groq", True)
    assert [(i.proveedor, i.numero, i.resultado) for i in intentos] == [
        ("gemini", 1, "error"),
        ("gemini", 2, "error"),
        ("gemini", 3, "error"),
        ("groq", 1, "ok"),
    ]
    assert respuesta.errores[0].intentos == 3


async def test_un_error_no_reintentable_pasa_de_inmediato_y_abre_el_circuito(intentos):
    pasos = [Paso("gemini", "g", _falla(_error_http(401))), Paso("groq", "q", _responde)]
    primera = await con_respaldo("clasificacion", pasos)
    segunda = await con_respaldo("clasificacion", pasos)
    assert primera.errores[0].tipo is TipoError.AUTENTICACION
    assert segunda.errores[0].tipo is TipoError.CIRCUITO_ABIERTO
    assert [i.resultado for i in intentos] == ["error", "ok", "omitido", "ok"]


async def test_se_recupera_en_el_segundo_intento(intentos):
    respuestas = iter([_error_http(429), None])

    async def llamar() -> str:
        if error := next(respuestas):
            raise error
        return "respuesta"

    respuesta = await con_respaldo("x", [Paso("gemini", "g", llamar)])
    assert not respuesta.respaldo
    assert [i.numero for i in intentos] == [1, 2]


async def test_si_todos_fallan_el_error_dice_si_conviene_reintentar(intentos):
    sin_red = _falla(httpx.ConnectError("sin red"))
    with pytest.raises(SinProveedorDisponible) as error:
        await con_respaldo("x", [Paso("gemini", "g", sin_red), Paso("groq", "q", sin_red)])
    assert error.value.reintentable
    with pytest.raises(SinProveedorDisponible) as error:
        await con_respaldo("x", [Paso("otro", "g", _falla(_error_http(404)))])
    assert not error.value.reintentable


@pytest.mark.parametrize(("estado", "causa", "reintentable"), [(503, TipoError.SERVIDOR, True), (401, TipoError.AUTENTICACION, False)])
async def test_con_el_circuito_abierto_se_informa_el_problema_de_fondo(intentos, estado, causa, reintentable):
    pasos = [Paso("gemini", "g", _falla(_error_http(estado)))]
    for _ in range(2):  # 503 abre el circuito al quinto fallo seguido; 401, en el primero
        with pytest.raises(SinProveedorDisponible):
            await con_respaldo("x", pasos)
    with pytest.raises(SinProveedorDisponible) as error:
        await con_respaldo("x", pasos)
    assert error.value.errores[0].tipo is TipoError.CIRCUITO_ABIERTO
    assert (error.value.tipo, error.value.reintentable) == (causa, reintentable)


def test_el_circuito_se_abre_se_prueba_y_se_cierra():
    circuito = Circuito("gemini", umbral=2, enfriamiento_s=0)
    fallo = ErrorProveedor(TipoError.SERVIDOR, "gemini", "g")
    circuito.registrar_fallo(fallo)
    assert circuito.estado is EstadoCircuito.CERRADO
    circuito.registrar_fallo(fallo)
    assert circuito.estado is EstadoCircuito.ABIERTO
    assert circuito.permitir()  # terminó la pausa: se permite una llamada de prueba
    assert circuito.estado is EstadoCircuito.SEMIABIERTO
    circuito.registrar_exito()
    assert circuito.estado is EstadoCircuito.CERRADO


def test_los_errores_de_la_solicitud_no_abren_el_circuito():
    circuito = Circuito("gemini", umbral=1)
    circuito.registrar_fallo(ErrorProveedor(TipoError.CONTENIDO_BLOQUEADO, "gemini", "g"))
    assert circuito.estado is EstadoCircuito.CERRADO


async def test_el_contexto_se_hereda_en_las_tareas_hijas():
    async def leer() -> str | None:
        return contexto_actual().expediente_id

    with en_contexto(origen="pipeline", expediente_id="EXP-2026-000001"):
        assert await asyncio.create_task(leer()) == "EXP-2026-000001"
    assert contexto_actual().expediente_id is None
