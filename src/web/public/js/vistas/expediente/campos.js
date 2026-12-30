/** Columna de campos extraídos: valor, evidencia, confianza y corrección. */

import { barra } from "../../componentes/barras.js";
import { nombreProveedor, vacio } from "../../componentes/etiquetas.js";
import { ICONOS } from "../../componentes/iconos.js";
import { cantidad } from "../../nucleo/formato.js";
import { html } from "../../nucleo/html.js";
import { esEditable, mostrarValor, textoEditable } from "./valores.js";

const UMBRAL_REVISION = 0.9;
const UMBRAL_BAJO = 0.8;
const LECTURA = { pdf: "del PDF completo", texto: "del texto del PDF", imagen: "de la imagen de las páginas" };

const campoPorRevisar = ({ corregido, confianza: valor }) => !corregido && valor < UMBRAL_REVISION;

/** El documento necesita que una persona confirme un campo o indique su tipo. */
export const porRevisar = ({ estado, campos }) => estado === "no_reconocido" || Object.values(campos).some(campoPorRevisar);

/**
 * `editando` es la clave del campo en edición, `revelados` los valores sensibles que la persona ya consultó y `puedeOperar`
 * habilita corregir, revelar y clasificar.
 */
export function columnaDeCampos(documento, { tipos, editando, revelados, puedeOperar, procesando }) {
  return html`<div class="cabeza"><h2>Campos extraídos</h2><p class="meta">${procedencia(documento)}</p></div>
    ${contenido(documento, { tipos, editando, revelados, puedeOperar, procesando })}`;
}

function contenido(documento, opciones) {
  const { tipos, puedeOperar, procesando } = opciones;
  if (documento.estado === "invalido") return vacio("No se pudo leer el archivo", documento.error?.mensaje);
  if (documento.estado === "no_reconocido") return clasificacionManual(tipos, puedeOperar);
  if (!Object.keys(documento.campos).length) return vacio(procesando ? "Los campos aparecen al terminar la extracción" : "Sin campos extraídos");
  return html`<div class="campos">${tipos.get(documento.tipo).campos.map((definicion) => campo(definicion, documento.campos[definicion.clave], opciones))}</div>`;
}

const clasificacionManual = (tipos, puedeOperar) =>
  vacio(
    "Documento no reconocido",
    puedeOperar ? "Indica qué documento es y el procesador extraerá sus campos." : "Un analista debe indicar qué documento es.",
    puedeOperar &&
      html`<div class="opciones">
        ${[...tipos.values()].map(({ clave, nombre }) => html`<button class="boton chico" data-accion="clasificar" data-tipo="${clave}">${nombre}</button>`)}
      </div>`,
  );

function campo({ clave, etiqueta, tipo }, dato, { editando, revelados, puedeOperar }) {
  const texto = revelados.get(clave) ?? mostrarValor(dato.valor, tipo);
  return html`<div class="campo ${campoPorRevisar(dato) && "por-revisar"} ${dato.corregido && "corregido"}">
    <div>
      <span class="etiqueta">${etiqueta}${dato.corregido && ` (corregido por ${dato.corregido_por})`}</span>
      <span class="valor ${texto === null && "ausente"}">${texto ?? "No encontrado"}${dato.sensible && texto !== null && puedeOperar && !revelados.has(clave) && botonRevelar(etiqueta, clave)}</span>
    </div>
    <div class="controles">
      ${!dato.corregido && confianza(dato.confianza)}
      ${puedeOperar && esEditable(tipo) && html`<button class="boton texto chico" data-accion="editar" data-clave="${clave}">Corregir</button>`}
    </div>
    ${dato.evidencia && html`<p class="evidencia"><strong>Evidencia${dato.pagina && ` en la página ${dato.pagina}`}:</strong> ${dato.evidencia}</p>`}
    ${editando === clave && editor(clave, etiqueta, tipo, dato)}
  </div>`;
}

export const botonRevelar = (etiqueta, clave, accion = "revelar") =>
  html`<button class="boton icono" data-accion="${accion}" data-clave="${clave}" title="Mostrar (la consulta queda en la auditoría)" aria-label="Mostrar ${etiqueta}">${ICONOS.ver}</button>`;

function confianza(valor) {
  const tono = valor >= UMBRAL_REVISION ? "ok" : valor >= UMBRAL_BAJO ? "alerta" : "falla";
  return html`<span class="confianza" title="Confianza de la lectura">${barra(valor, tono)}<span class="cifra">${Math.round(valor * 100)}</span></span>`;
}

const editor = (clave, etiqueta, tipo, dato) =>
  html`<form class="editor" data-accion="corregir" data-clave="${clave}" data-tipo="${tipo}">
    ${entrada(etiqueta, tipo, dato)}
    <input class="entrada" name="motivo" maxlength="300" placeholder="Motivo (opcional)" aria-label="Motivo de la corrección" />
    <button class="boton chico principal" type="submit">Guardar</button>
    <button class="boton chico" type="button" data-accion="cancelarEdicion">Cancelar</button>
  </form>`;

function entrada(etiqueta, tipo, { valor, sensible }) {
  if (tipo === "booleano") {
    return html`<select class="entrada" name="valor" aria-label="${etiqueta}">
      <option value="true" ${valor === true && "selected"}>Sí</option><option value="false" ${valor === false && "selected"}>No</option>
    </select>`;
  }
  const ayuda = sensible ? "Escribe el valor completo" : tipo === "lista" ? "Separa cada elemento con punto y coma" : tipo === "fecha" ? "dd/mm/aaaa" : "";
  return html`<input class="entrada" name="valor" value="${sensible ? "" : textoEditable(valor)}" placeholder="${ayuda}" aria-label="${etiqueta}" required />`;
}

function procedencia({ proveedor, respaldo, modo_extraccion: modo, paginas, tiene_texto: conTexto }) {
  const lectura = proveedor && `Leído por ${nombreProveedor(proveedor)}${respaldo ? " como respaldo" : ""} a partir ${LECTURA[modo]}`;
  const formato = paginas && `${cantidad(paginas, "página")}, ${conTexto ? "con capa de texto" : "escaneo sin texto"}`;
  return [lectura, formato].filter(Boolean).join(". ");
}
