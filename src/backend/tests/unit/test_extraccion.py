"""Lectura de documentos: solicitudes a cada proveedor, respaldo y verificación de la evidencia."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import httpx
import pytest
from app.expedientes.dominio import TIPOS
from app.expedientes.extraccion import MotorExtraccion
from app.expedientes.pdf import inspeccionar
from app.modelos.errores import SinProveedorDisponible, TipoError
from app.modelos.resiliencia import Politica, configurar
from app.prompting import cargar_catalogo

from tests.dobles import completar, crear_settings
from tests.documentos import crear_caso

BOLETA = crear_caso("compra-deuda-completa", date(2026, 12, 18)).documentos[0]
ESCANEO = crear_caso("boletas-escaneadas", date(2026, 12, 18)).documentos[0]


@pytest.fixture(autouse=True)
def _sin_esperas():
    configurar(Politica(espera_inicial_s=0, espera_maxima_s=0.01))


def _gemini(datos: dict[str, Any]) -> httpx.Response:
    candidato = {"content": {"parts": [{"text": json.dumps(datos, ensure_ascii=False)}]}, "finishReason": "STOP"}
    return httpx.Response(200, json={"candidates": [candidato], "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 120}})


class Proveedores:
    """Transporte HTTP que responde por cada proveedor y guarda las solicitudes."""

    def __init__(self, **respuestas: Any) -> None:
        self._respuestas = respuestas
        self.solicitudes: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, solicitud: httpx.Request) -> httpx.Response:
        proveedor = "gemini" if "generativelanguage" in solicitud.url.host else "groq"
        cuerpo = json.loads(solicitud.content)
        self.solicitudes.append((proveedor, cuerpo))
        respuesta = self._respuestas[proveedor]
        return respuesta(cuerpo) if callable(respuesta) else respuesta

    def motor(self, **settings: Any) -> MotorExtraccion:
        return MotorExtraccion(crear_settings(**settings), cargar_catalogo(), httpx.AsyncClient(transport=httpx.MockTransport(self)))


def _extraccion(documento: Any = BOLETA, **cambios: Any) -> dict[str, Any]:
    return {"campos": {**documento.esperado["campos"], **cambios}, "observaciones": ["Sello poco legible."]}


async def test_gemini_recibe_el_pdf_y_un_esquema():
    proveedores = Proveedores(gemini=_gemini({"tipo": "boleta_pago", "confianza": 0.99, "motivo": "Título del documento."}))
    lectura = await proveedores.motor().clasificar(BOLETA.pdf, inspeccionar(BOLETA.pdf))
    assert lectura.datos["tipo"] == "boleta_pago"
    assert (lectura.proveedor, lectura.modo, lectura.respaldo) == ("gemini", "pdf", False)
    _, cuerpo = proveedores.solicitudes[0]
    assert cuerpo["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "application/pdf"
    assert "enum" in cuerpo["generationConfig"]["responseJsonSchema"]["properties"]["tipo"]


async def test_la_extraccion_normaliza_los_campos_y_conserva_la_evidencia():
    proveedores = Proveedores(gemini=_gemini(_extraccion()))
    lectura = await proveedores.motor().extraer(BOLETA.pdf, inspeccionar(BOLETA.pdf), TIPOS["boleta_pago"])
    assert set(lectura.datos["campos"]) == {c.clave for c in TIPOS["boleta_pago"].campos}
    assert lectura.datos["campos"]["neto"]["valor"] == BOLETA.esperado["campos"]["neto"]["valor"]
    assert lectura.datos["sin_evidencia"] == 0
    assert lectura.datos["observaciones"] == ["Sello poco legible."]


async def test_un_valor_cuya_evidencia_no_esta_en_el_pdf_pierde_confianza():
    inventado = {"valor": 9999.0, "evidencia": "NETO A PAGAR S/ 9,999.00", "pagina": 1, "confianza": 0.99}
    proveedores = Proveedores(gemini=_gemini(_extraccion(neto=inventado)))
    lectura = await proveedores.motor().extraer(BOLETA.pdf, inspeccionar(BOLETA.pdf), TIPOS["boleta_pago"])
    assert lectura.datos["campos"]["neto"]["confianza"] == 0.8
    assert lectura.datos["sin_evidencia"] == 1


async def test_si_gemini_falla_groq_lee_el_texto_del_pdf():
    groq = completar({"content": json.dumps({"tipo": "boleta_pago", "confianza": 0.97, "motivo": "x"})})
    proveedores = Proveedores(gemini=httpx.Response(503, text="overloaded"), groq=groq)
    lectura = await proveedores.motor().clasificar(BOLETA.pdf, inspeccionar(BOLETA.pdf))
    assert (lectura.proveedor, lectura.modo, lectura.respaldo) == ("groq", "texto", True)
    assert lectura.errores[0]["tipo"] == "servidor"
    assert [p for p, _ in proveedores.solicitudes] == ["gemini", "gemini", "gemini", "groq"]
    solicitud = proveedores.solicitudes[-1][1]
    assert "BOLETA DE PAGO DE REMUNERACIONES" in solicitud["messages"][1]["content"]
    assert solicitud["response_format"]["json_schema"]["strict"] is True


async def test_un_escaneo_sin_modelo_de_vision_explica_que_falta():
    proveedores = Proveedores(gemini=httpx.Response(401))
    with pytest.raises(SinProveedorDisponible) as error:
        await proveedores.motor().clasificar(ESCANEO.pdf, inspeccionar(ESCANEO.pdf))
    assert "MODELO_VISION_RESPALDO" in error.value.errores[-1].detalle


async def test_un_escaneo_con_modelo_de_vision_se_envia_como_imagen():
    groq = completar({"content": json.dumps({"tipo": "boleta_pago", "confianza": 0.9, "motivo": "x"})})
    proveedores = Proveedores(gemini=httpx.Response(401), groq=groq)
    motor = proveedores.motor(modelo_vision_respaldo="groq:modelo-de-vision")
    lectura = await motor.clasificar(ESCANEO.pdf, inspeccionar(ESCANEO.pdf))
    assert (lectura.modelo, lectura.modo) == ("modelo-de-vision", "imagen")
    contenido = proveedores.solicitudes[-1][1]["messages"][1]["content"]
    assert contenido[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


async def test_si_el_modelo_no_admite_esquemas_se_usa_el_modo_json():
    def gemini(cuerpo: dict[str, Any]) -> httpx.Response:
        if "responseJsonSchema" in cuerpo["generationConfig"]:
            return httpx.Response(400, text='Unknown name "responseJsonSchema": Cannot find field.')
        return _gemini({"tipo": "boleta_pago", "confianza": 1, "motivo": "x"})

    proveedores = Proveedores(gemini=gemini)
    motor = proveedores.motor()
    info = inspeccionar(BOLETA.pdf)
    assert (await motor.clasificar(BOLETA.pdf, info)).datos["tipo"] == "boleta_pago"
    assert "cumpla este esquema" in proveedores.solicitudes[-1][1]["systemInstruction"]["parts"][0]["text"]
    await motor.clasificar(BOLETA.pdf, info)
    assert len(proveedores.solicitudes) == 3  # la segunda vez ya no intenta con el esquema


async def test_un_tipo_desconocido_cuenta_como_otro():
    proveedores = Proveedores(gemini=_gemini({"tipo": "pasaporte", "confianza": "alta", "motivo": None}))
    lectura = await proveedores.motor().clasificar(BOLETA.pdf, inspeccionar(BOLETA.pdf))
    assert lectura.datos == {"tipo": "otro", "confianza": 0.5, "motivo": ""}


async def test_sin_claves_el_error_lo_dice():
    motor = Proveedores().motor(gemini_api_key=None, groq_api_key="sin-configurar")
    with pytest.raises(SinProveedorDisponible) as error:
        await motor.clasificar(BOLETA.pdf, inspeccionar(BOLETA.pdf))
    assert error.value.tipo is TipoError.SIN_CLAVE
