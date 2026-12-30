/** Riel del pipeline: las etapas del expediente, su duración, el proveedor que respondió y dónde falló. */

import { duracion } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";
import { EN_PIPELINE, enPipeline, nombreError, nombreProveedor } from "./etiquetas.js";
import { ICONOS } from "./iconos.js";

const TAREAS = {
  recepcion: "Verifica los archivos",
  clasificacion: "Identifica el documento",
  extraccion: "Lee campos y evidencia",
  validacion: "Aplica reglas y cruces",
  decision: "Recomienda un resultado",
  registro: "Cierra la trazabilidad",
};
const SITUACION = { ok: "hecho", alerta: "alerta", error: "error", en_curso: "en-curso" };
const ICONO = { hecho: ICONOS.ok, alerta: ICONOS.alerta, error: ICONOS.falla };

/**
 * Situación de cada etapa. `etapas` trae una fila por ejecución (vale la última). Mientras el expediente se procesa, los
 * `eventos` en vivo van adelante de ellas: la etapa del último evento es la que está en curso.
 */
export function situacionDeEtapas(catalogo, { etapas, ...expediente }, eventos = []) {
  const ultimas = new Map(etapas.map((etapa) => [etapa.etapa, etapa]));
  const recientes = new Map(eventos.map((evento) => [evento.etapa, evento]));
  const actual = indiceDeLaUltima(catalogo, eventos);
  return catalogo.map(({ clave, nombre }, i) => {
    const etapa = ultimas.get(clave);
    let situacion = etapa ? SITUACION[etapa.estado] : "pendiente";
    if (enPipeline(expediente) && i === actual && recientes.get(clave).estado === "en_curso") situacion = "en-curso";
    if (situacion === "en-curso" && i < actual) situacion = SITUACION[recientes.get(clave)?.estado] ?? "hecho";
    if (expediente.estado === "error" && expediente.error?.etapa === clave) situacion = "error";
    return {
      clave,
      nombre,
      situacion,
      tarea: TAREAS[clave],
      duracionMs: situacion === "en-curso" ? null : (etapa?.duracion_ms ?? null),
      proveedor: etapa?.proveedor ?? null,
      respaldo: etapa?.respaldo ?? false,
      tipoError: situacion === "error" ? (etapa?.tipo_error ?? null) : null,
    };
  });
}

/** Posición de la etapa del último evento del pipeline, sin contar las acciones de las personas; -1 si no hay. */
function indiceDeLaUltima(catalogo, eventos) {
  const claves = catalogo.map(({ clave }) => clave);
  return claves.indexOf(eventos.findLast(({ etapa }) => claves.includes(etapa))?.etapa);
}

function pie({ tipoError, proveedor, respaldo }) {
  if (tipoError) return html`<div class="pie atencion">${nombreError(tipoError)}</div>`;
  if (proveedor) return html`<div class="pie ${respaldo && "atencion"}">${respaldo && "Respaldo: "}${nombreProveedor(proveedor)}</div>`;
  return null;
}

export const riel = (etapas) =>
  html`<ol class="riel">
    ${etapas.map(
      (etapa) => html`<li class="${etapa.situacion}" ${etapa.situacion === "en-curso" && html`aria-current="step"`}>
        <span class="punto">${ICONO[etapa.situacion]}</span>
        <div class="nombre">${etapa.nombre}</div>
        <div class="tarea">${etapa.tarea}</div>
        ${etapa.duracionMs !== null && html`<div class="tiempo">${duracion(etapa.duracionMs)}</div>`}${pie(etapa)}
      </li>`,
    )}
  </ol>`;

/** Versión de una línea para la bandeja, a partir de la etapa actual. */
export function situacionResumida(catalogo, expediente) {
  const actual = catalogo.findIndex(({ clave }) => clave === expediente.etapa_actual);
  return catalogo.map(({ clave }, i) => {
    if (expediente.estado === "error") return i < actual ? "hecho" : i === Math.max(actual, 0) ? "error" : "pendiente";
    if (EN_PIPELINE.includes(expediente.estado)) return i < actual ? "hecho" : i === actual ? "en-curso" : "pendiente";
    return clave === "validacion" && (expediente.alertas || expediente.fallas) ? "alerta" : "hecho";
  });
}

export const rielResumido = (situaciones) => html`<span class="riel-resumido" aria-hidden="true">${situaciones.map((s) => html`<i class="${s}"></i>`)}</span>`;
