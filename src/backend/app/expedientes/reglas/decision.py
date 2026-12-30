"""Recomendación del sistema y borrador de la comunicación al cliente. La decisión final es siempre humana."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

from ..dominio import TIPO_OTRO, Estado, Resultado
from ..valores import MESES, fmt_fecha, fmt_monto, plural, sumar_meses
from .modelo import DocumentoEvaluable, GrupoReglas, Regla, Solicitud, todas
from .reclamo import operaciones, vencimiento


@dataclass
class Decision:
    """Recomendación para un expediente."""

    nivel: Literal["ok", "alerta", "falla"]
    estado: Estado
    resultado: Resultado
    titulo: str
    texto: str
    motivo: str | None = None
    mensaje_titulo: str | None = None
    mensaje_texto: str | None = None
    acciones: list[str] = field(default_factory=list)
    vencimiento: date | None = None  # plazo legal de un reclamo

    def como_dict(self) -> dict[str, Any]:
        datos = asdict(self)
        datos["vencimiento"] = self.vencimiento.isoformat() if self.vencimiento else None
        return datos


@dataclass(frozen=True)
class _Caso:
    """Lo que necesita un borrador de comunicación."""

    solicitud: Solicitud
    documentos: list[DocumentoEvaluable]
    fallas: frozenset[str]
    hoy: date

    @property
    def nombre(self) -> str | None:
        return self.solicitud.cliente or next((d.valor("titular") for d in self.documentos if d.valor("titular")), None)

    @property
    def saludo(self) -> str:
        return f"Estimado(a) {self.nombre or 'cliente'}"

    def documento(self, tipo: str) -> DocumentoEvaluable | None:
        return next((d for d in self.documentos if d.tipo == tipo), None)


@dataclass(frozen=True)
class _Comunicacion:
    titulo: str  # título de la recomendación
    encabezado: str  # nombre del borrador
    texto: str


# ------------------------------------------------------------------ borradores según la causa
def _pedir_sustento(caso: _Caso) -> _Comunicacion:
    monto = f" por {fmt_monto(caso.solicitud.monto)}" if caso.solicitud.monto else ""
    return _Comunicacion(
        "Documentación incompleta: se solicita al cliente",
        "Mensaje al cliente",
        f"{caso.saludo}:\n\nRecibimos su solicitud{monto}. Para continuar necesitamos sustentar sus ingresos. Adjunte en la app uno de "
        f"estos documentos:\n\n- Sus 3 últimos recibos por honorarios ({_meses_previos(caso.hoy, 3)}).\n"
        f"- Su declaración jurada anual de renta {caso.hoy.year - 1}.\n\nApenas los cargue, continuaremos con su evaluación.",
    )


def _observar_poliza(caso: _Caso) -> _Comunicacion:
    poliza = caso.documento("poliza_seguro")
    numero = f" N.° {poliza.valor('numero_poliza')}" if poliza and poliza.valor("numero_poliza") else ""
    credito = f" de su crédito N.° {caso.solicitud.credito}" if caso.solicitud.credito else ""
    if "suma" in caso.fallas and poliza:
        causa = (
            f"La suma asegurada de {fmt_monto(poliza.monto('suma_asegurada'))} es menor que el saldo del crédito ({fmt_monto(caso.solicitud.saldo_credito)})."
        )
    else:
        causa = "La póliza no incluye todas las coberturas exigidas."
    return _Comunicacion(
        "Endoso observado: póliza no equivalente",
        "Carta de observación al cliente",
        f"{caso.saludo}:\n\nEvaluamos la póliza{numero} presentada para el endoso del seguro de desgravamen{credito}. {causa} Para aprobar el "
        "endoso, solicite a su aseguradora la modificación correspondiente. Mientras tanto se mantiene vigente el seguro actual.",
    )


def _pedir_boletas(caso: _Caso) -> _Comunicacion:
    boleta = caso.documento("boleta_pago")
    periodo = str(boleta.valor("periodo") or "").lower() if boleta else ""
    descuadre = "cuadre" in caso.fallas
    causa = (
        "Los importes de la boleta no cuadran entre sí, por lo que necesitamos una copia emitida por su empleador."
        if descuadre
        else f"La boleta recibida corresponde a {periodo or 'un periodo anterior'}."
    )
    return _Comunicacion(
        "Observado: inconsistencias en la boleta" if descuadre else "Observado: boleta desactualizada",
        "Mensaje al cliente",
        f"{caso.saludo}:\n\nPara continuar con su solicitud necesitamos sus dos últimas boletas de pago ({_meses_previos(caso.hoy, 2)}). {causa}\n\n"
        "Puede adjuntarlas en la app o entregarlas en la agencia.",
    )


def _documentos_de_otra_persona(caso: _Caso) -> _Comunicacion:
    return _Comunicacion(
        "Observado: documentos de otra persona",
        "Mensaje al cliente",
        f"{caso.saludo}:\n\nAlgunos documentos de su solicitud no están a su nombre o no coinciden con su DNI. Para continuar, adjunte en la app "
        "los documentos emitidos a nombre del titular de la solicitud.",
    )


def _pedir_constancia(caso: _Caso) -> _Comunicacion:
    return _Comunicacion(
        "Observado: constancia de deuda ausente o vencida",
        "Mensaje al cliente",
        f"{caso.saludo}:\n\nPara continuar con la compra de deuda necesitamos una constancia de saldo vigente a la fecha estimada de desembolso. "
        "Solicítela a la otra entidad y adjúntela en la app.",
    )


# Se usa el primer borrador cuyas causas coinciden con alguna regla fallida.
_COMUNICACIONES: tuple[tuple[frozenset[str], Callable[[_Caso], _Comunicacion]], ...] = (
    (frozenset({"sustento", "suficiencia"}), _pedir_sustento),
    (frozenset({"suma", "coberturas"}), _observar_poliza),
    (frozenset({"cuadre", "periodo"}), _pedir_boletas),
    (frozenset({"cruce", "titular", "dni"}), _documentos_de_otra_persona),
)


def _comunicacion(caso: _Caso) -> _Comunicacion | None:
    for causas, redactar in _COMUNICACIONES:
        if causas & caso.fallas:
            return redactar(caso)
    if caso.solicitud.proceso == "compra_deuda" and caso.fallas & {"constancia", "vigencia"}:
        return _pedir_constancia(caso)
    return None


# ------------------------------------------------------------------ decisión
def decidir(solicitud: Solicitud, documentos: list[DocumentoEvaluable], grupos: list[GrupoReglas], hoy: date, numero: str) -> Decision:
    """Recomendación según las reglas evaluadas."""
    reglas = todas(grupos)
    fallas = [r for r in reglas if r.estado == "falla"]
    alertas = [r for r in reglas if r.estado == "alerta"]
    caso = _Caso(solicitud, documentos, frozenset(r.id for r in fallas), hoy)
    if solicitud.proceso == "reclamo":
        return _derivar_reclamo(caso, fallas, alertas, numero)
    if not fallas and not alertas:
        return _aprobar_paso_directo(caso)
    return _pedir_revision(caso, fallas, alertas)


def _aprobar_paso_directo(caso: _Caso) -> Decision:
    es_endoso = caso.solicitud.proceso == "endoso_seguro"
    neto = next((m for d in caso.documentos if (m := d.monto("neto")) is not None), None)
    return Decision(
        nivel="ok",
        estado=Estado.LISTO,
        resultado=Resultado.DIRECTO,
        titulo="Expediente completo y consistente",
        texto=f"Todas las validaciones se cumplen: el expediente pasa a {'registro del endoso' if es_endoso else 'evaluación crediticia'} sin "
        f"digitación ni revisión manual{f', con un ingreso neto validado de {fmt_monto(neto)}' if neto else ''}. "
        "La decisión final la toma el área responsable.",
        acciones=["registrar_endoso" if es_endoso else "enviar_evaluacion"],
    )


def _pedir_revision(caso: _Caso, fallas: list[Regla], alertas: list[Regla]) -> Decision:
    comunicacion = _comunicacion(caso) if fallas else None
    motivos = [r.nombre for r in fallas or alertas]
    if any(d.tipo == TIPO_OTRO for d in caso.documentos) and not fallas:
        titulo = "Revisión por excepción: documento no reconocido"
    elif comunicacion:
        titulo = comunicacion.titulo
    else:
        titulo = "Observado: validaciones no cumplidas" if fallas else "Requiere revisión del analista"
    resumen = []
    if fallas:
        resumen.append(f"{plural(len(fallas), 'validación no se cumple', 'validaciones no se cumplen')}")
    if alertas:
        resumen.append(f"{plural(len(alertas), 'punto requiere', 'puntos requieren')} criterio")
    return Decision(
        nivel="falla" if fallas else "alerta",
        estado=Estado.OBSERVADO if fallas else Estado.EN_REVISION,
        resultado=Resultado.OBSERVADO if comunicacion else Resultado.EXCEPCION,
        titulo=titulo,
        texto=f"{' y '.join(resumen)}: {'; '.join(m[0].lower() + m[1:] for m in motivos)}.",
        motivo=motivos[0],
        mensaje_titulo=comunicacion.encabezado if comunicacion else None,
        mensaje_texto=comunicacion.texto if comunicacion else None,
        acciones=["observar_y_notificar", "derivar_especialista"] if fallas else ["aprobar_revision", "observar_y_notificar"],
    )


def _derivar_reclamo(caso: _Caso, fallas: list[Regla], alertas: list[Regla], numero: str) -> Decision:
    reclamo = caso.documento("reclamo")
    presentado, limite = vencimiento(reclamo, caso.hoy)
    monto = reclamo.monto("monto_reclamado") if reclamo else None
    cantidad = len(operaciones(reclamo)) if reclamo else 0
    detalle = plural(cantidad, "operación no reconocida", "operaciones no reconocidas") if cantidad else "las operaciones reclamadas"
    producto = str((reclamo.valor("producto") if reclamo else None) or "su producto").lower()
    bloqueo = " Su tarjeta permanece bloqueada y la reposición está en trámite." if reclamo and reclamo.valor("bloqueo_reportado") else ""
    return Decision(
        nivel="alerta" if fallas or alertas else "ok",
        estado=Estado.DERIVADO,
        resultado=Resultado.EXCEPCION if fallas else Resultado.DIRECTO,
        titulo="Reclamo registrado y derivado",
        texto=f"Se deriva al área especializada con vencimiento legal el {fmt_fecha(limite)} "
        f"({fmt_monto(monto) if monto else 'monto por confirmar'}). El acuse de recibo queda listo para enviarse.",
        motivo=fallas[0].nombre if fallas else None,
        mensaje_titulo="Acuse de recibo al cliente",
        mensaje_texto=f"{caso.saludo}:\n\nRegistramos su reclamo N.° R-{numero.removeprefix('EXP-')} del {fmt_fecha(presentado)} por {detalle} en "
        f"{producto}{f', por un total de {fmt_monto(monto)}' if monto else ''}.\n\nSu caso fue derivado al equipo especializado y le responderemos "
        f"a más tardar el {fmt_fecha(limite)}, dentro del plazo de 15 días hábiles.{bloqueo}\n\nAtentamente,\nAtención de Reclamos",
        acciones=["confirmar_derivacion", "reasignar"],
        vencimiento=limite,
    )


def decidir_sin_documentos(solicitud: Solicitud) -> Decision:
    """Ningún documento del expediente se pudo abrir."""
    return Decision(
        nivel="falla",
        estado=Estado.OBSERVADO,
        resultado=Resultado.OBSERVADO,
        titulo="Documentos no procesables: se solicita una copia nueva",
        texto="Ningún documento del expediente se pudo leer (dañado, protegido con contraseña o vacío).",
        motivo="Documento ilegible",
        mensaje_titulo="Mensaje al cliente",
        mensaje_texto=f"Estimado(a) {solicitud.cliente or 'cliente'}:\n\nNo pudimos abrir los documentos que adjuntó a su solicitud. Envíenos una copia "
        "en PDF sin contraseña desde la app o en la agencia.",
        acciones=["observar_y_notificar"],
    )


def _meses_previos(hoy: date, cantidad: int) -> str:
    """Los últimos meses completos: "octubre y noviembre de 2026"."""
    meses = [sumar_meses(hoy.replace(day=1), -n) for n in range(cantidad, 0, -1)]
    partes = []
    for mes, siguiente in zip(meses, [*meses[1:], None], strict=True):
        con_anio = siguiente is None or siguiente.year != mes.year
        partes.append(f"{MESES[mes.month - 1]} de {mes.year}" if con_anio else MESES[mes.month - 1])
    return f"{', '.join(partes[:-1])} y {partes[-1]}" if len(partes) > 1 else partes[0]
