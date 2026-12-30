/** Formato de números, fechas y duraciones para Perú. */

const SIN_DATO = "-";
const ZONA = "America/Lima";
const MINUTO = 60;
const HORA = 60 * MINUTO;
const DIA = 24 * HORA;

const decimales = (cantidad) => new Intl.NumberFormat("es-PE", { minimumFractionDigits: cantidad, maximumFractionDigits: cantidad });
const FORMATOS = [decimales(0), decimales(1), decimales(2)];
const FORMATO_FECHA = new Intl.DateTimeFormat("es-PE", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: ZONA });
const FORMATO_HORA = new Intl.DateTimeFormat("es-PE", { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZone: ZONA });

const falta = (valor) => valor == null || Number.isNaN(Number(valor));

export const numero = (valor, digitos = 0) => (falta(valor) ? SIN_DATO : FORMATOS[digitos].format(valor));
export const monto = (valor) => (falta(valor) ? SIN_DATO : `S/ ${FORMATOS[2].format(valor)}`);
export const porcentaje = (proporcion, digitos = 0) => (falta(proporcion) ? SIN_DATO : `${FORMATOS[digitos].format(proporcion * 100)} %`);

export const fecha = (iso) => (iso ? FORMATO_FECHA.format(new Date(iso)) : SIN_DATO);
export const hora = (iso) => (iso ? FORMATO_HORA.format(new Date(iso)) : SIN_DATO);
export const fechaHora = (iso) => (iso ? `${fecha(iso)} ${hora(iso).slice(0, 5)}` : SIN_DATO);

export function duracion(ms) {
  if (falta(ms)) return SIN_DATO;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const segundos = ms / 1000;
  if (segundos < MINUTO) return `${FORMATOS[1].format(segundos)} s`;
  const enteros = Math.round(segundos);
  if (enteros < HORA) return `${Math.floor(enteros / MINUTO)} min ${enteros % MINUTO} s`;
  return `${Math.floor(enteros / HORA)} h ${Math.round((enteros % HORA) / MINUTO)} min`;
}

/** Cronómetro: 75 segundos es "1:15". */
export const minutosYSegundos = (segundos) => `${Math.floor(segundos / MINUTO)}:${String(Math.floor(segundos % MINUTO)).padStart(2, "0")}`;

/** Distancia a una fecha: "en 5 h" o "hace 3 días". */
export function relativo(iso, ahora = Date.now()) {
  if (!iso) return SIN_DATO;
  const segundos = (new Date(iso) - ahora) / 1000;
  const lapso = Math.abs(segundos);
  const [cantidad, unidad] = lapso < HORA ? [lapso / MINUTO, "min"] : lapso < 2 * DIA ? [lapso / HORA, "h"] : [lapso / DIA, "días"];
  return `${segundos >= 0 ? "en" : "hace"} ${Math.round(cantidad)} ${unidad}`;
}

export const cantidad = (total, singular, plural = `${singular}s`) => `${numero(total)} ${total === 1 ? singular : plural}`;
