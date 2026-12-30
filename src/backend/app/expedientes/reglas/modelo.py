"""Entradas y resultados del motor de reglas."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

from ..valores import a_fecha, a_numero, similitud_nombres, solo_digitos

EstadoRegla = Literal["ok", "alerta", "falla", "na"]


@dataclass
class Regla:
    """Resultado de una validación."""

    id: str
    nombre: str
    estado: EstadoRegla
    detalle: str
    norma: str = ""
    documento_id: str | None = None

    @classmethod
    def segun(cls, cumple: bool, id_: str, nombre: str, *, si: str, no: str, norma: str = "", si_no: EstadoRegla = "falla") -> Regla:
        """Regla ``ok`` con el detalle ``si`` cuando se cumple; en caso contrario, ``si_no`` con el detalle ``no``."""
        return cls(id_, nombre, "ok" if cumple else si_no, si if cumple else no, norma)


@dataclass
class GrupoReglas:
    """Reglas de un documento, o del expediente completo si no tiene ``documento_id``."""

    titulo: str
    reglas: list[Regla]
    documento_id: str | None = None

    def __post_init__(self) -> None:
        for regla in self.reglas:
            regla.documento_id = regla.documento_id or self.documento_id


@dataclass
class Solicitud:
    """Datos que acompañan a los documentos: los ingresa el asesor o llegan del canal."""

    proceso: str
    cliente: str | None = None
    dni: str | None = None
    monto: float | None = None
    plazo_meses: int | None = None
    credito: str | None = None  # endoso: número del crédito
    saldo_credito: float | None = None  # endoso
    plazo_restante_meses: int | None = None  # endoso
    tarjeta: str | None = None  # reclamo: últimos 4 dígitos

    @classmethod
    def desde_dict(cls, datos: dict[str, Any]) -> Solicitud:
        conocidos = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in datos.items() if k in conocidos})


@dataclass
class DocumentoEvaluable:
    """Documento clasificado, con sus campos ``{clave: {valor, confianza, corregido}}``."""

    id: str
    tipo: str
    campos: dict[str, dict[str, Any]] = field(default_factory=dict)

    def valor(self, clave: str) -> Any:
        return (self.campos.get(clave) or {}).get("valor")

    def monto(self, clave: str) -> float | None:
        return a_numero(self.valor(clave))

    def fecha(self, clave: str) -> Any:
        return a_fecha(self.valor(clave))

    def confianza(self, clave: str) -> float | None:
        """Confianza del campo; un campo corregido por el analista tiene confianza total."""
        campo = self.campos.get(clave) or {}
        if campo.get("corregido"):
            return 1.0
        confianza = campo.get("confianza")
        return float(confianza) if isinstance(confianza, int | float) else None

    def por_revisar(self, umbral: float) -> list[str]:
        """Campos sin corregir cuya confianza no alcanza el umbral. Un campo sin valor tiene confianza baja."""
        return [clave for clave in self.campos if (self.confianza(clave) or 0.0) < umbral]


def reglas_de_identidad(solicitud: Solicitud, documento: DocumentoEvaluable, articulo: str) -> list[Regla]:
    """El titular y el DNI del documento son los del solicitante. ``articulo``: "del recibo", "de la póliza"."""
    if not solicitud.cliente:
        return [Regla("titular", f"Titular {articulo}", "na", "Expediente sin solicitante registrado: se valida solo la consistencia del documento.")]
    titular = documento.valor("titular")
    similitud = similitud_nombres(titular, solicitud.cliente)
    reglas = [
        Regla.segun(
            similitud >= 0.99,
            "titular",
            f"Titular {articulo} es el solicitante",
            si=f"{titular} coincide con el solicitante.",
            no=f"Coincidencia de {round(similitud * 100)} % entre «{titular or 'sin titular'}» y «{solicitud.cliente}».",
            si_no="alerta" if similitud >= 0.6 else "falla",
        )
    ]
    dni = solo_digitos(documento.valor("dni"))
    if dni and solicitud.dni:
        reglas.append(
            Regla.segun(
                dni == solicitud.dni,
                "dni",
                "DNI coincide con el solicitante",
                si="Validado contra la solicitud.",
                no="El DNI del documento no corresponde al solicitante.",
            )
        )
    return reglas


def grupo_no_procesables(documentos: Iterable[dict[str, Any]]) -> GrupoReglas:
    """Una regla fallida por cada archivo que la recepción no pudo abrir."""
    return GrupoReglas(
        "Recepción",
        [
            Regla(
                "legible",
                f"«{d['nombre_archivo']}» se puede procesar",
                "falla",
                (d["error"] or {}).get("mensaje", "Documento no procesable."),
                "Control de recepción",
                d["id"],
            )
            for d in documentos
        ],
    )


def todas(grupos: Iterable[GrupoReglas]) -> list[Regla]:
    return [regla for grupo in grupos for regla in grupo.reglas]


def como_filas(grupos: Iterable[GrupoReglas]) -> list[dict[str, Any]]:
    """Reglas listas para guardarse, con el título de su grupo."""
    return [{**asdict(regla), "grupo": grupo.titulo} for grupo in grupos for regla in grupo.reglas]
