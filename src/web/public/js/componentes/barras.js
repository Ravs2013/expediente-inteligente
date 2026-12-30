/** Barras horizontales en SVG: el ancho va en atributos porque la CSP no admite estilos en línea. */

import { html } from "../nucleo/html.js";

/** Barra de 0 a 100 %. `tono` elige el color por clase. */
export function barra(proporcion, tono = "azul") {
  const ancho = Math.round(Math.min(1, Math.max(0, proporcion || 0)) * 1000) / 10;
  return html`<svg class="barra ${tono}" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect class="fondo" width="100" height="8" /><rect class="valor" width="${ancho}" height="8" /></svg>`;
}

/**
 * Gráfico de barras con etiqueta y valor. Cada fila es `{ etiqueta, series: [{ valor, texto, tono }] }`; todas comparten
 * la escala del mayor valor.
 */
export function graficoDeBarras(filas) {
  const maximo = Math.max(...filas.flatMap(({ series }) => series.map(({ valor }) => valor || 0)), Number.EPSILON);
  return html`<dl class="grafico-barras">
    ${filas.map(
      ({ etiqueta, series }) => html`<dt>${etiqueta}</dt>
        <dd>${series.map(({ valor, texto, tono }) => html`<div>${barra(valor / maximo, tono)}<span class="cifra">${texto}</span></div>`)}</dd>`,
    )}
  </dl>`;
}

export const leyenda = (series) => html`<div class="leyenda">${series.map(([nombre, tono]) => html`<span><i class="${tono}"></i>${nombre}</span>`)}</div>`;
