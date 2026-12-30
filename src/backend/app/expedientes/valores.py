"""Interpretación de valores con las convenciones peruanas: fechas, montos, RUC, días hábiles y nombres.

Lo que extrae un modelo llega como texto o número; estas funciones lo convierten en valores comparables.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")

# Feriados nacionales de fecha fija (Decreto Legislativo N.° 713 y sus modificatorias).
_FERIADOS_FIJOS = frozenset({(1, 1), (5, 1), (6, 7), (6, 29), (7, 23), (7, 28), (7, 29), (8, 6), (8, 30), (10, 8), (11, 1), (12, 8), (12, 9), (12, 25)})


def hoy_lima() -> date:
    return datetime.now(LIMA).date()


# ------------------------------------------------------------------ calendario
def domingo_de_pascua(anio: int) -> date:
    """Algoritmo gregoriano anónimo (Meeus/Jones/Butcher)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes, dia = divmod(h + m - 7 * n + 114, 31)
    return date(anio, mes, dia + 1)


def es_feriado(d: date) -> bool:
    """Feriados nacionales fijos, Jueves Santo y Viernes Santo."""
    dias_a_pascua = (domingo_de_pascua(d.year) - d).days
    return (d.month, d.day) in _FERIADOS_FIJOS or dias_a_pascua in (2, 3)


def es_habil(d: date) -> bool:
    return d.weekday() < 5 and not es_feriado(d)


def sumar_dias_habiles(desde: date, dias: int) -> date:
    actual = desde
    while dias > 0:
        actual += timedelta(days=1)
        if es_habil(actual):
            dias -= 1
    return actual


def dias_habiles_entre(desde: date, hasta: date) -> int:
    """Días hábiles transcurridos después de ``desde`` y hasta ``hasta`` inclusive."""
    return sum(es_habil(desde + timedelta(days=n)) for n in range(1, (hasta - desde).days + 1))


def meses_entre(desde: date, hasta: date) -> int:
    return (hasta.year - desde.year) * 12 + (hasta.month - desde.month)


def sumar_meses(d: date, meses: int) -> date:
    anio, mes = divmod(d.year * 12 + d.month - 1 + meses, 12)
    return date(anio, mes + 1, min(d.day, calendar.monthrange(anio, mes + 1)[1]))


# ------------------------------------------------------------------ interpretación
def normalizar(texto: Any) -> str:
    """Mayúsculas sin tildes ni signos y con espacios simples."""
    descompuesto = unicodedata.normalize("NFD", str(texto or ""))
    sin_tildes = "".join(ch for ch in descompuesto if unicodedata.category(ch) != "Mn").upper()
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", sin_tildes).split())


def similitud_nombres(a: Any, b: Any) -> float:
    """Proporción de palabras en común entre dos nombres (0 a 1), sin importar tildes ni orden."""
    palabras_a, palabras_b = set(normalizar(a).split()), set(normalizar(b).split())
    if not palabras_a or not palabras_b:
        return 0.0
    return len(palabras_a & palabras_b) / max(len(palabras_a), len(palabras_b))


def solo_digitos(valor: Any) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def a_numero(valor: Any) -> float | None:
    """Interpreta ``"S/ 4,450.10"``, ``"4.450,10"`` o ``4450.1``."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, int | float):
        return float(valor)
    limpio = re.sub(r"[^\d.,-]", "", str(valor))
    if "," in limpio and "." in limpio:
        # El último separador es el decimal.
        limpio = limpio.replace(",", "") if limpio.rfind(".") > limpio.rfind(",") else limpio.replace(".", "").replace(",", ".")
    elif "," in limpio:
        es_separador_de_miles = len(limpio.rsplit(",", 1)[1]) == 3
        limpio = limpio.replace(",", "" if es_separador_de_miles else ".")
    try:
        return float(limpio)
    except ValueError:
        return None


def a_fecha(valor: Any) -> date | None:
    """Interpreta ``"30/11/2026"``, ``"2026-11-30"``, ``"Noviembre 2026"`` o ``"11 de diciembre de 2026"``."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if m := re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", texto):
        return _fecha(int(m[3]), int(m[2]), int(m[1]))
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", texto):
        return _fecha(int(m[1]), int(m[2]), int(m[3]))
    return _fecha_en_palabras(re.sub(r"\bset(iembre)?\b", "septiembre", normalizar(texto).lower()))


def _fecha(anio: int, mes: int, dia: int) -> date | None:
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


def _fecha_en_palabras(texto: str) -> date | None:
    """Mes en palabras con año y, si aparece, el día; sin día se toma el primero del mes."""
    anio = re.search(r"\b(\d{4})\b", texto)
    for mes, nombre in enumerate(MESES, start=1):
        if anio and (hallado := re.search(rf"(?:\b(\d{{1,2}}) (?:de )?)?\b(?:{nombre}|{nombre[:3]})\b", texto)):
            return _fecha(int(anio[1]), mes, int(hallado[1]) if hallado[1] else 1)
    return None


def ruc_valido(ruc: Any) -> bool:
    """Formato (10, 15, 17 o 20 más 9 dígitos) y dígito verificador módulo 11 de SUNAT."""
    digitos = solo_digitos(ruc)
    if not re.fullmatch(r"(10|15|17|20)\d{9}", digitos):
        return False
    suma = sum(peso * int(d) for peso, d in zip((5, 4, 3, 2, 7, 6, 5, 4, 3, 2), digitos[:10], strict=True))
    resto = 11 - suma % 11
    return {10: 0, 11: 1}.get(resto, resto) == int(digitos[10])


def cuota(monto: float, tea: float, meses: int) -> float:
    """Cuota mensual con amortización francesa. ``tea`` en decimal (0.22 = 22 %)."""
    tasa_mensual: float = (1 + tea) ** (1 / 12) - 1
    descuento: float = (1 + tasa_mensual) ** -meses
    return monto * tasa_mensual / (1 - descuento)


# ------------------------------------------------------------------ presentación
def fmt_monto(valor: float | None) -> str:
    return "sin dato" if valor is None else f"S/ {valor:,.2f}"


def fmt_fecha(d: date | None) -> str:
    return "sin dato" if d is None else d.strftime("%d/%m/%Y")


def fmt_porcentaje(valor: float | None) -> str:
    return "sin dato" if valor is None else f"{round(valor * 100)} %"


def plural(cantidad: int, singular: str, plural_: str | None = None) -> str:
    """``plural(1, "documento")`` es "1 documento"; ``plural(3, "documento")`` es "3 documentos"."""
    return f"{cantidad} {singular if cantidad == 1 else plural_ or singular + 's'}"


def enmascarar(valor: Any) -> str:
    """Oculta un dato sensible y deja sus extremos: ``46218739`` se muestra como ``46****39``."""
    texto = str(valor if valor is not None else "")
    if "@" in texto:  # contacto: puede traer correo y teléfono
        sin_correos = re.sub(r"[^\s@]+@[^\s@]+", lambda m: f"{m[0][:2]}***@***", texto)
        return re.sub(r"\d(?=(?:\D*\d){2})", "*", sin_correos)
    if len(texto) <= 4:
        return "*" * len(texto)
    return texto[:2] + "*" * min(len(texto) - 4, 10) + texto[-2:]


def iniciales(nombre: str | None) -> str:
    return " ".join(f"{palabra[0]}." for palabra in (nombre or "").split())
