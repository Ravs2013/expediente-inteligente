/** Indicadores de la operación en un periodo. El análisis histórico, con cruces y tendencias, está en Power BI. */

import { graficoDeBarras, leyenda } from "../componentes/barras.js";
import { vacio } from "../componentes/etiquetas.js";
import { encabezado } from "../componentes/marco.js";
import { pedir } from "../nucleo/api.js";
import { $, delegar, pintar } from "../nucleo/dom.js";
import { cantidad, duracion, numero, porcentaje } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";
import { fijarParametros } from "../nucleo/rutas.js";

const PERIODOS = [7, 30, 90];
const PERIODO_INICIAL = 30;

export async function montar(raiz, { parametros, signal }) {
  let dias = PERIODOS.find((opcion) => String(opcion) === parametros.get("dias")) ?? PERIODO_INICIAL;
  pintar(
    raiz,
    html`${encabezado("Indicadores", "Desempeño de los procesos, el pipeline y el asistente.", html`<div class="segmentos" role="group" aria-label="Periodo" id="periodos"></div>`)}
      <div id="indicadores">${vacio("Calculando los indicadores")}</div>`,
  );

  async function cargar() {
    pintar(
      $("#periodos"),
      html`${PERIODOS.map((opcion) => html`<button data-accion="periodo" data-dias="${opcion}" aria-pressed="${String(opcion === dias)}">${opcion} días</button>`)}`,
    );
    pintar($("#indicadores"), tablero(await pedir(`/v1/indicadores?dias=${dias}`, { signal })));
  }

  async function periodo({ dataset }) {
    dias = Number(dataset.dias);
    fijarParametros("indicadores", { dias });
    await cargar();
  }

  delegar(raiz, "click", { periodo }, signal);
  await cargar();
}

/** Totales de todos los procesos. Cada promedio se pondera por los expedientes sobre los que se calculó. */
export function resumir(procesos) {
  const suma = (valor) => procesos.reduce((total, proceso) => total + valor(proceso), 0);
  const promedio = (clave, peso) => {
    const total = suma((p) => p[peso]);
    return total ? suma((p) => (p[clave] ?? 0) * p[peso]) / total : null;
  };
  const minutosLiberados = suma((p) => p.cerrados * Math.max(0, p.minutos_referencia - (p.minutos_revision ?? 0)));
  return {
    expedientes: suma((p) => p.expedientes),
    cerrados: suma((p) => p.cerrados),
    directo: promedio("directo", "procesados"),
    sla: promedio("sla", "expedientes"),
    horasLiberadas: minutosLiberados / 60,
  };
}

function tablero({ procesos, etapas, motivos, asistente }) {
  const total = resumir(procesos);
  if (!total.expedientes && !asistente.preguntas) return vacio("Sin actividad en este periodo", "Los indicadores aparecen con los primeros expedientes.");
  return html`<div class="cifras">
      ${cifra("Expedientes ingresados", numero(total.expedientes), cantidad(total.cerrados, "cerrado"))}
      ${cifra("Procesamiento directo", porcentaje(total.directo), "sin excepciones ni observaciones")}
      ${cifra("Dentro de SLA", porcentaje(total.sla), "cerrados o aún en plazo")}
      ${cifra("Horas liberadas", numero(total.horasLiberadas, 1), "estimadas con los minutos de referencia")}
    </div>
    <section class="panel"><div class="cabeza"><h2>Procesos</h2></div>${tablaDeProcesos(procesos)}</section>
    <div class="dos-columnas">
      <section class="panel"><div class="cabeza"><h2>Minutos por expediente</h2></div>
        ${graficoDeBarras(procesos.map(({ proceso, minutos_referencia: referencia, minutos_revision: revision }) => ({
          etiqueta: proceso,
          series: [
            { valor: referencia, texto: numero(referencia), tono: "neutro" },
            { valor: revision, texto: numero(revision, 1), tono: "azul" },
          ],
        })))}
        ${leyenda([["Referencia del trabajo manual", "neutro"], ["Revisión registrada", "azul"]])}
      </section>
      <section class="panel"><div class="cabeza"><h2>Duración media por etapa</h2></div>${graficoDeEtapas(etapas)}</section>
      <section class="panel"><div class="cabeza"><h2>Reglas que originan excepciones</h2></div>
        ${motivos.length
          ? graficoDeBarras(motivos.map(({ motivo, expedientes }) => ({ etiqueta: motivo, series: [{ valor: expedientes, texto: numero(expedientes), tono: "alerta" }] })))
          : vacio("Ningún expediente con excepciones")}
      </section>
      <section class="panel"><div class="cabeza"><h2>Asistente IA</h2></div>${resumenDelAsistente(asistente)}</section>
    </div>`;
}

const cifra = (rotulo, valor, nota) => html`<div class="panel cifra-clave"><span>${rotulo}</span><strong>${valor}</strong><small>${nota}</small></div>`;

const tablaDeProcesos = (procesos) =>
  html`<div class="desplazable"><table class="tabla">
    <thead><tr><th>Proceso</th><th class="numero">Expedientes</th><th class="numero">Cerrados</th><th class="numero">Directo</th><th class="numero">Dentro de SLA</th><th class="numero">Re-trabajo</th></tr></thead>
    <tbody>
      ${procesos.map(
        (p) => html`<tr>
          <td>${p.proceso}</td><td class="numero">${numero(p.expedientes)}</td><td class="numero">${numero(p.cerrados)}</td>
          <td class="numero">${porcentaje(p.directo)}</td><td class="numero">${porcentaje(p.sla)}</td><td class="numero">${porcentaje(p.retrabajo)}</td>
        </tr>`,
      )}
    </tbody>
  </table></div>`;

function graficoDeEtapas(etapas) {
  if (!etapas.length) return vacio("Sin ejecuciones del pipeline");
  return html`${graficoDeBarras(etapas.map(({ etapa, segundos }) => ({ etiqueta: etapa, series: [{ valor: segundos, texto: duracion(segundos * 1000), tono: "azul" }] })))}
    <div class="desplazable"><table class="tabla compacta">
      <thead><tr><th>Etapa</th><th class="numero">Ejecuciones</th><th class="numero">Con respaldo</th><th class="numero">Con error</th></tr></thead>
      <tbody>
        ${etapas.map(({ etapa, ejecuciones, respaldo, error }) => html`<tr><td>${etapa}</td><td class="numero">${numero(ejecuciones)}</td><td class="numero">${porcentaje(respaldo, 1)}</td><td class="numero">${porcentaje(error, 1)}</td></tr>`)}
      </tbody>
    </table></div>`;
}

function resumenDelAsistente(asistente) {
  if (!asistente.preguntas) return vacio("Sin preguntas en este periodo");
  const datos = [
    ["Preguntas", numero(asistente.preguntas)],
    ["Latencia mediana", duracion(asistente.latencia_ms)],
    ["Fundamentación media", asistente.fundamentacion === null ? "Sin evaluar" : `${numero(asistente.fundamentacion, 1)} de 5`],
    ["Respuestas del proveedor de respaldo", porcentaje(asistente.respaldo, 1)],
    ["Preguntas bloqueadas", porcentaje(asistente.bloqueadas, 1)],
    ["Costo de los modelos", `USD ${numero(asistente.costo_usd, 2)}`],
  ];
  return html`<dl class="lista-datos">${datos.map(([nombre, valor]) => html`<div><dt>${nombre}</dt><dd>${valor}</dd></div>`)}</dl>`;
}
