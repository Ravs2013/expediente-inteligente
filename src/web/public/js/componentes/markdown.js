/** Subconjunto de Markdown de las respuestas del asistente: párrafos, listas, tablas, negrita, cursiva y citas [n]. */

import { escapar, seguro } from "../nucleo/html.js";

const VINETA = /^\s*[-*]\s+/;
const NUMERADA = /^\s*\d{1,2}[.)]\s+/;
const FILA = /^\s*\|.*\|\s*$/;
const SEPARADOR = /^\s*\|(\s*:?-+:?\s*\|)+\s*$/;
const TITULO = /^#{1,4}\s+/;

function enLinea(texto) {
  return escapar(texto)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|\W)_([^_]+)_(?=\W|$)/g, "$1<em>$2</em>")
    .replace(/\[(\d{1,2})\]/g, '<span class="cita">$1</span>');
}

const lista = (etiqueta, marca) => (lineas) => `<${etiqueta}>${lineas.map((l) => `<li>${enLinea(l.replace(marca, ""))}</li>`).join("")}</${etiqueta}>`;

function tabla(lineas) {
  const celdas = (linea) => linea.trim().slice(1, -1).split("|").map((celda) => enLinea(celda.trim()));
  const [encabezado, ...filas] = lineas.filter((linea) => !SEPARADOR.test(linea)).map(celdas);
  const fila = (valores, etiqueta) => `<tr>${valores.map((valor) => `<${etiqueta}>${valor}</${etiqueta}>`).join("")}</tr>`;
  return `<table><thead>${fila(encabezado, "th")}</thead><tbody>${filas.map((valores) => fila(valores, "td")).join("")}</tbody></table>`;
}

const parrafos = (lineas) =>
  lineas
    .filter((linea) => linea.trim())
    .map((linea) => (TITULO.test(linea) ? `<p><strong>${enLinea(linea.replace(TITULO, ""))}</strong></p>` : `<p>${enLinea(linea)}</p>`))
    .join("");

const BLOQUES = [
  { coincide: (linea) => VINETA.test(linea), convertir: lista("ul", VINETA) },
  { coincide: (linea) => NUMERADA.test(linea), convertir: lista("ol", NUMERADA) },
  { coincide: (linea) => FILA.test(linea), convertir: tabla },
  { coincide: () => true, convertir: parrafos },
];

export function markdown(texto) {
  const grupos = [];
  for (const linea of texto.split("\n")) {
    const bloque = BLOQUES.find(({ coincide }) => coincide(linea));
    if (grupos.at(-1)?.bloque === bloque) grupos.at(-1).lineas.push(linea);
    else grupos.push({ bloque, lineas: [linea] });
  }
  return seguro(grupos.map(({ bloque, lineas }) => bloque.convertir(lineas)).join(""));
}
