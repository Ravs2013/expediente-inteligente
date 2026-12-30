"""Etapas del pipeline que ejecuta el procesador: clasificación, extracción, validación, decisión y registro.

Cada paso escribe en la línea de tiempo del expediente (``exp.eventos``) y en la duración por etapa (``exp.etapas``). Si
ningún proveedor de IA responde, el error indica si conviene reintentar: el procesador devuelve entonces el mensaje a la
cola; si no, el expediente queda en ``error`` con una sugerencia.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from datetime import time as hora
from typing import Any

from ..modelos.errores import SinProveedorDisponible, descripcion, sugerencia
from ..modelos.resiliencia import en_contexto
from . import reglas
from .almacen import Almacen
from .dominio import (
    SISTEMA,
    TEA_EVALUACION,
    TIPO_OTRO,
    TIPOS,
    UMBRAL_CLASIFICACION,
    UMBRAL_REVISION,
    Estado,
    EstadoEvento,
    Etapa,
    TipoDocumento,
    nombre_tipo,
)
from .extraccion import Lectura, MotorExtraccion
from .pdf import InfoPdf, inspeccionar
from .reglas.modelo import como_filas, todas
from .repositorio import Fila, RepositorioExpedientes
from .valores import LIMA, cuota, fmt_porcentaje, hoy_lima, plural

log = logging.getLogger("expediente.pipeline")

ACTOR = "procesador"
MAX_OBSERVACIONES_VISIBLES = 3


class ErrorPipeline(RuntimeError):
    """El pipeline no pudo terminar. ``reintentable`` decide si el expediente vuelve a la cola."""

    def __init__(self, etapa: str, tipo: str, mensaje: str, *, reintentable: bool, sugerencia: str | None = None) -> None:
        super().__init__(mensaje)
        self.etapa = etapa
        self.tipo = tipo
        self.mensaje = mensaje
        self.reintentable = reintentable
        self.sugerencia = sugerencia

    def como_dict(self) -> dict[str, Any]:
        return {"etapa": self.etapa, "tipo": self.tipo, "mensaje": self.mensaje, "reintentable": self.reintentable, "sugerencia": self.sugerencia}


@dataclass
class _Ejecucion:
    """Una pasada del pipeline sobre un expediente."""

    expediente_id: str
    intento: int
    contenidos: dict[str, tuple[bytes, InfoPdf]] = field(default_factory=dict)


@dataclass
class _ResumenEtapa:
    """Con qué se cierra una etapa que usa modelos."""

    lecturas: list[Lectura] = field(default_factory=list)

    @property
    def respaldo(self) -> bool:
        return any(lectura.respaldo for lectura in self.lecturas)

    @property
    def proveedor(self) -> str | None:
        """Proveedor que leyó más documentos."""
        conteo = Counter(lectura.proveedor for lectura in self.lecturas)
        return conteo.most_common(1)[0][0] if conteo else None


class Pipeline:
    def __init__(self, repo: RepositorioExpedientes, almacen: Almacen, motor: MotorExtraccion) -> None:
        self._repo = repo
        self._almacen = almacen
        self._motor = motor

    async def procesar(self, expediente_id: str) -> Estado | None:
        """Ejecuta las etapas pendientes y devuelve el estado final; ``None`` si el expediente no existe o está cerrado."""
        expediente = await self._repo.tomar_para_proceso(expediente_id)
        if expediente is None:
            return None
        ejecucion = _Ejecucion(expediente_id, expediente["intentos"])
        inicio = time.perf_counter()
        with en_contexto(origen="pipeline", expediente_id=expediente_id):
            try:
                await self._clasificar(ejecucion)
                await self._extraer(ejecucion)
                estado = await self.validar(expediente_id, actor=ACTOR, intento=ejecucion.intento)
                await self._registrar(ejecucion, inicio)
            except ErrorPipeline as error:
                await self._registrar_fallo(ejecucion, error)
                raise
            except Exception as exc:
                log.exception("Error inesperado en el pipeline", extra={"expediente": expediente_id})
                fallo = ErrorPipeline(SISTEMA, "interno", f"Error interno del procesador ({type(exc).__name__}).", reintentable=True)
                await self._registrar_fallo(ejecucion, fallo)
                raise fallo from exc
        return estado

    # ------------------------------------------------------------------ clasificación y extracción
    async def _clasificar(self, ejecucion: _Ejecucion) -> None:
        documentos = await self._repo.documentos(ejecucion.expediente_id)
        pendientes = [d for d in documentos if d["estado"] == "recibido"]
        async with self._etapa_con_modelos(ejecucion, Etapa.CLASIFICACION, pendientes) as resumen:
            for documento in pendientes:
                pdf, info = await self._contenido(ejecucion, documento)
                await self._evento(ejecucion, Etapa.CLASIFICACION, "en_curso", f"Clasificando «{documento['nombre_archivo']}».", documento)
                inicio = time.perf_counter()
                lectura = await self._leer(documento, Etapa.CLASIFICACION, self._motor.clasificar(pdf, info))
                resumen.lecturas.append(lectura)
                await self._guardar_clasificacion(ejecucion, documento, lectura, _ms(inicio))

    async def _guardar_clasificacion(self, ejecucion: _Ejecucion, documento: Fila, lectura: Lectura, duracion_ms: int) -> None:
        tipo, confianza = lectura.datos["tipo"], lectura.datos["confianza"]
        reconocido = tipo != TIPO_OTRO and confianza >= UMBRAL_CLASIFICACION
        await self._repo.actualizar_documento(
            documento["id"],
            tipo=tipo if reconocido else TIPO_OTRO,
            confianza_clasificacion=confianza,
            estado="clasificado" if reconocido else "no_reconocido",
            proveedor=lectura.proveedor,
            modelo=lectura.modelo,
            respaldo=lectura.respaldo,
            modo_extraccion=lectura.modo,
        )
        nombre = documento["nombre_archivo"]
        if reconocido:
            mensaje = f"«{nombre}»: {nombre_tipo(tipo).lower()} (confianza {fmt_porcentaje(confianza)}). {_procedencia(lectura)}"
        else:
            parecido = f" (se parece a {nombre_tipo(tipo).lower()}, confianza {fmt_porcentaje(confianza)})" if tipo != TIPO_OTRO else ""
            mensaje = f"«{nombre}» no corresponde a un tipo reconocido{parecido}: requiere clasificación manual."
        await self._evento(
            ejecucion,
            Etapa.CLASIFICACION,
            "ok" if reconocido and not lectura.respaldo else "alerta",
            mensaje,
            documento,
            duracion_ms=duracion_ms,
            detalle={**lectura.procedencia(), "motivo": lectura.datos["motivo"]},
        )

    async def _extraer(self, ejecucion: _Ejecucion) -> None:
        documentos = await self._repo.documentos(ejecucion.expediente_id)
        pendientes = [d for d in documentos if d["estado"] == "clasificado"]
        async with self._etapa_con_modelos(ejecucion, Etapa.EXTRACCION, pendientes) as resumen:
            for documento in pendientes:
                tipo = TIPOS[documento["tipo"]]
                pdf, info = await self._contenido(ejecucion, documento)
                mensaje = f"Extrayendo los campos de {tipo.nombre.lower()} («{documento['nombre_archivo']}»)."
                await self._evento(ejecucion, Etapa.EXTRACCION, "en_curso", mensaje, documento)
                inicio = time.perf_counter()
                lectura = await self._leer(documento, Etapa.EXTRACCION, self._motor.extraer(pdf, info, tipo))
                resumen.lecturas.append(lectura)
                await self._guardar_extraccion(ejecucion, documento, tipo, lectura, _ms(inicio))

    async def _guardar_extraccion(self, ejecucion: _Ejecucion, documento: Fila, tipo: TipoDocumento, lectura: Lectura, duracion_ms: int) -> None:
        campos: dict[str, dict[str, Any]] = lectura.datos["campos"]
        await self._repo.guardar_campos(documento["id"], ejecucion.expediente_id, campos)
        await self._repo.actualizar_documento(
            documento["id"],
            estado="extraido",
            proveedor=lectura.proveedor,
            modelo=lectura.modelo,
            respaldo=lectura.respaldo,
            modo_extraccion=lectura.modo,
            duracion_ms=duracion_ms,
        )
        hallados = [c["confianza"] for c in campos.values() if c["valor"] is not None]
        bajos = [clave for clave, c in campos.items() if c["valor"] is not None and c["confianza"] < UMBRAL_REVISION]
        partes = [f"{len(hallados)} de {len(campos)} campos"]
        if hallados:
            partes.append(f"confianza media de {fmt_porcentaje(sum(hallados) / len(hallados))}")
        if bajos:
            partes.append(f"{len(bajos)} bajo el umbral de revisión ({', '.join(tipo.etiqueta(c) for c in bajos[:3])})")
        if sin_evidencia := lectura.datos["sin_evidencia"]:
            partes.append(f"{sin_evidencia} sin evidencia en el texto")
        await self._evento(
            ejecucion,
            Etapa.EXTRACCION,
            "alerta" if bajos or lectura.respaldo else "ok",
            f"{tipo.nombre}: {', '.join(partes)}. {_procedencia(lectura)}",
            documento,
            duracion_ms=duracion_ms,
            detalle={**lectura.procedencia(), "bajo_umbral": bajos, "sin_valor": [c for c, dato in campos.items() if dato["valor"] is None]},
        )
        for observacion in lectura.datos["observaciones"][:MAX_OBSERVACIONES_VISIBLES]:
            await self._evento(ejecucion, Etapa.EXTRACCION, "info", f"Observación del modelo: {observacion}", documento)

    async def _leer(self, documento: Fila, etapa: Etapa, lectura: Any) -> Lectura:
        """Espera la lectura de un documento y traduce el fallo de todos los proveedores a un error del pipeline."""
        with en_contexto(documento_id=documento["id"]):
            try:
                resultado: Lectura = await lectura
            except SinProveedorDisponible as exc:
                causas = "; ".join(f"{_nombre_proveedor(e.proveedor)}: {descripcion(e.motivo)[:-1].lower()}" for e in exc.errores)
                accion = "clasificar" if etapa is Etapa.CLASIFICACION else "extraer"
                raise ErrorPipeline(
                    etapa,
                    exc.tipo.value,
                    f"No se pudo {accion} «{documento['nombre_archivo']}» ({causas}).",
                    reintentable=exc.reintentable,
                    sugerencia=sugerencia(exc.tipo),
                ) from exc
        return resultado

    async def _contenido(self, ejecucion: _Ejecucion, documento: Fila) -> tuple[bytes, InfoPdf]:
        if documento["id"] not in ejecucion.contenidos:
            datos = await self._almacen.leer(documento["ruta"])
            ejecucion.contenidos[documento["id"]] = (datos, inspeccionar(datos))
        return ejecucion.contenidos[documento["id"]]

    # ------------------------------------------------------------------ validación y decisión
    async def validar(self, expediente_id: str, *, actor: str, intento: int = 1, motivo: str | None = None) -> Estado:
        """Evalúa las reglas y recalcula la recomendación. Se usa en el pipeline y después de cada corrección humana."""
        expediente = await self._repo.expediente(expediente_id)
        if expediente is None:
            raise ErrorPipeline(Etapa.VALIDACION, "no_encontrado", "El expediente no existe.", reintentable=False)
        documentos = await self._repo.documentos(expediente_id)
        campos = await self._repo.campos(expediente_id)
        datos = {**expediente["solicitud"], "proceso": expediente["proceso"], "cliente": expediente["cliente"], "dni": expediente["dni"]}
        solicitud = reglas.Solicitud.desde_dict(datos)
        evaluables = [reglas.DocumentoEvaluable(d["id"], d["tipo"], campos.get(d["id"], {})) for d in documentos if d["estado"] != "invalido"]

        async with self._etapa(expediente_id, Etapa.VALIDACION, intento) as cierre:
            grupos = reglas.evaluar(solicitud, evaluables, hoy_lima())
            if invalidos := [d for d in documentos if d["estado"] == "invalido"]:
                grupos.insert(0, reglas.grupo_no_procesables(invalidos))
            await self._repo.reemplazar_reglas(expediente_id, como_filas(grupos))
            conteo: Counter[str] = Counter(regla.estado for regla in todas(grupos))
            nivel: EstadoEvento = "error" if conteo["falla"] else "alerta" if conteo["alerta"] else "ok"
            cierre["estado"] = "ok" if nivel == "ok" else "alerta"
            await self._repo.evento(expediente_id, Etapa.VALIDACION, nivel, _resumen_reglas(conteo, motivo), intento=intento, actor=actor, detalle=dict(conteo))

        async with self._etapa(expediente_id, Etapa.DECISION, intento) as cierre:
            decision = reglas.decidir(solicitud, evaluables, grupos, hoy_lima(), expediente_id) if evaluables else reglas.decidir_sin_documentos(solicitud)
            cambios: dict[str, Any] = {
                "decision": decision.como_dict(),
                "resultado": decision.resultado.value,
                "tipo_ingreso": _tipo_ingreso(expediente["proceso"], evaluables),
                "ahorro_mensual": _ahorro_mensual(solicitud, evaluables),
            }
            if expediente["estado"] != Estado.CERRADO:
                cambios["estado"] = decision.estado.value
            if decision.vencimiento:
                cambios["sla_vence"] = datetime.combine(decision.vencimiento, hora.max, tzinfo=LIMA)
            await self._repo.actualizar_expediente(expediente_id, **cambios)
            cierre["estado"] = "ok" if decision.nivel == "ok" else "alerta"
            await self._repo.evento(
                expediente_id,
                Etapa.DECISION,
                "ok" if decision.nivel == "ok" else "alerta",
                f"{decision.titulo}. Resultado: {decision.resultado.lower()}.",
                intento=intento,
                actor=actor,
                detalle={"estado": decision.estado.value, "motivo": decision.motivo},
            )
        return decision.estado

    async def _registrar(self, ejecucion: _Ejecucion, inicio: float) -> None:
        async with self._etapa(ejecucion.expediente_id, Etapa.REGISTRO, ejecucion.intento):
            await self._repo.completar(ejecucion.expediente_id)
            duracion = time.perf_counter() - inicio
            await self._evento(ejecucion, Etapa.REGISTRO, "ok", f"Pipeline completado en {duracion:.1f} s.", duracion_ms=int(duracion * 1000))

    # ------------------------------------------------------------------ trazabilidad
    @asynccontextmanager
    async def _etapa(self, expediente_id: str, etapa: Etapa, intento: int) -> AsyncIterator[dict[str, Any]]:
        """Mide una etapa. El bloque puede ajustar con qué se cierra; si lanza un error, se cierra con su tipo."""
        etapa_id = await self._repo.iniciar_etapa(expediente_id, etapa, intento)
        cierre: dict[str, Any] = {"estado": "ok"}
        try:
            yield cierre
        except Exception as exc:
            await self._repo.cerrar_etapa(etapa_id, "error", tipo_error=getattr(exc, "tipo", "interno"))
            raise
        await self._repo.cerrar_etapa(etapa_id, **cierre)

    @asynccontextmanager
    async def _etapa_con_modelos(self, ejecucion: _Ejecucion, etapa: Etapa, pendientes: Sequence[Fila]) -> AsyncIterator[_ResumenEtapa]:
        """Etapa que lee documentos con IA. Sin documentos pendientes no se registra."""
        resumen = _ResumenEtapa()
        if not pendientes:
            yield resumen
            return
        async with self._etapa(ejecucion.expediente_id, etapa, ejecucion.intento) as cierre:
            yield resumen
            cierre.update(estado="alerta" if resumen.respaldo else "ok", proveedor=resumen.proveedor, respaldo=resumen.respaldo)

    async def _evento(self, ejecucion: _Ejecucion, etapa: Etapa, estado: EstadoEvento, mensaje: str, documento: Fila | None = None, **campos: Any) -> None:
        documento_id = documento["id"] if documento else None
        await self._repo.evento(ejecucion.expediente_id, etapa, estado, mensaje, actor=ACTOR, intento=ejecucion.intento, documento_id=documento_id, **campos)

    async def _registrar_fallo(self, ejecucion: _Ejecucion, error: ErrorPipeline) -> None:
        await self._repo.actualizar_expediente(ejecucion.expediente_id, estado=Estado.ERROR.value, error=error.como_dict())
        await self._repo.evento(ejecucion.expediente_id, error.etapa, "error", error.mensaje, actor=ACTOR, intento=ejecucion.intento, detalle=error.como_dict())


# ------------------------------------------------------------------ textos y cálculos
def _ms(inicio: float) -> int:
    return int((time.perf_counter() - inicio) * 1000)


def _nombre_proveedor(proveedor: str) -> str:
    return proveedor.capitalize()


def _procedencia(lectura: Lectura) -> str:
    """Quién leyó el documento y, si hubo respaldo, por qué no respondió el proveedor principal."""
    if not lectura.errores:
        return f"Leído con {_nombre_proveedor(lectura.proveedor)}."
    error = lectura.errores[-1]
    intentos = f" tras {plural(error['intentos'], 'intento')}" if error["intentos"] > 1 else ""
    return (
        f"Leído con {_nombre_proveedor(lectura.proveedor)}, porque {_nombre_proveedor(error['proveedor'])} falló{intentos} ({error['mensaje'][:-1].lower()})."
    )


def _resumen_reglas(conteo: Counter[str], motivo: str | None) -> str:
    partes = [plural(conteo["ok"], "cumple", "cumplen")]
    if conteo["alerta"]:
        partes.append(plural(conteo["alerta"], "requiere criterio", "requieren criterio"))
    if conteo["falla"]:
        partes.append(plural(conteo["falla"], "no cumple", "no cumplen"))
    total = plural(conteo.total(), "regla evaluada", "reglas evaluadas")
    return f"{total}{f' por {motivo}' if motivo else ''}: {', '.join(partes)}."


def _tipo_ingreso(proceso: str, documentos: list[reglas.DocumentoEvaluable]) -> str | None:
    if proceso not in ("prestamo_personal", "compra_deuda"):
        return None
    tipos = {d.tipo for d in documentos}
    if "boleta_pago" in tipos:
        return "Mixto" if "recibo_honorarios" in tipos else "Dependiente"
    return "Independiente" if "recibo_honorarios" in tipos else None


def _ahorro_mensual(solicitud: reglas.Solicitud, documentos: list[reglas.DocumentoEvaluable]) -> float | None:
    """Ahorro estimado en una compra de deuda: cuota a la TEA actual menos cuota a la TEA de evaluación."""
    if solicitud.proceso != "compra_deuda" or not solicitud.plazo_meses:
        return None
    ahorro = 0.0
    for constancia in (d for d in documentos if d.tipo == "constancia_deuda"):
        saldo, tea = constancia.monto("saldo_deudor"), (constancia.monto("tea") or 0.0) / 100
        if saldo and tea > TEA_EVALUACION:
            ahorro += cuota(saldo, tea, solicitud.plazo_meses) - cuota(saldo, TEA_EVALUACION, solicitud.plazo_meses)
    return round(ahorro, 2) or None
