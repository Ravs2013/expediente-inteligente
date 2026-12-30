/** Estado de los componentes y de los proveedores de modelos. */

import { insignia, nombreError, nombreOperacion, nombreProveedor, resultadoDeLlamada, vacio } from "../componentes/etiquetas.js";
import { encabezado } from "../componentes/marco.js";
import { pedir } from "../nucleo/api.js";
import { avisarError } from "../nucleo/avisos.js";
import { $, cada, pintar } from "../nucleo/dom.js";
import { cantidad, duracion, fechaHora, hora, numero, porcentaje } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";
import { crearRuta } from "../nucleo/rutas.js";

const INTERVALO_MS = 5000;
const FUNCIONES = {
  extraccion: "Lectura de documentos",
  asistente: "Respuestas del asistente",
  clasificacion_de_consultas: "Clasificación y verificación de preguntas",
};
const ORIGENES = { pipeline: "Pipeline", chat: "Asistente", evaluacion: "Evaluación" };
const SITUACIONES = {
  disponible: ["Disponible", "ok"],
  no_disponible: ["No responde", "falla"],
  sin_configurar: ["Sin configurar", "neutra"],
};

export async function montar(raiz, { signal }) {
  pintar(raiz, html`${encabezado("Plataforma", "Componentes en servicio y comportamiento de los proveedores de IA en las últimas 24 horas.")}<div id="estado"></div>`);
  const cargar = async () => pintar($("#estado"), estado(await pedir("/v1/plataforma", { signal })));
  await cargar();
  cada(INTERVALO_MS, () => cargar().catch(avisarError), signal);
}

const estado = ({ componentes, modelos, politica, circuitos, llamadas }) =>
  html`<section class="panel"><ul class="componentes">${componentes.map(componente)}</ul></section>
    <div class="dos-columnas">${circuitos.map((circuito) => proveedor(circuito, llamadas.proveedores))}</div>
    <div class="dos-columnas">
      <section class="panel"><div class="cabeza"><h2>Modelos por función</h2></div>${tablaDeModelos(modelos)}</section>
      <section class="panel"><div class="cabeza"><h2>Política de respaldo</h2></div>${reglasDeRespaldo(politica)}</section>
      <section class="panel"><div class="cabeza"><h2>Errores por tipo</h2></div>${tablaDeErrores(llamadas.errores)}</section>
      <section class="panel"><div class="cabeza"><h2>Últimas llamadas</h2></div>${tablaDeLlamadas(llamadas.ultimas)}</section>
    </div>`;

const componente = ({ nombre, estado: situacionActual, en_cola: enCola }) =>
  html`<li>
    <span>${nombre}</span>${insignia(...SITUACIONES[situacionActual])}
    ${enCola !== undefined && enCola !== null && html`<small>${cantidad(enCola, "expediente")} en espera</small>`}
  </li>`;

function situacion({ con_clave: conClave, estado: circuito, segundos_para_reintentar: segundos }) {
  if (!conClave) return insignia("Sin clave", "neutra");
  if (circuito === "abierto") return insignia(`En pausa por ${numero(segundos)} s`, "falla");
  return circuito === "semiabierto" ? insignia("Probando la recuperación", "alerta") : insignia("Operativo", "ok");
}

function proveedor(circuito, proveedores) {
  const uso = proveedores.find((p) => p.proveedor === circuito.proveedor);
  const error = circuito.ultimo_error;
  return html`<section class="panel">
    <div class="cabeza"><h2>${nombreProveedor(circuito.proveedor)}</h2>${situacion(circuito)}</div>
    <dl class="lista-datos">
      <div><dt>Llamadas</dt><dd>${numero(uso?.intentos ?? 0)}</dd></div>
      <div><dt>Correctas</dt><dd>${uso ? porcentaje(uso.correctas / uso.intentos) : "-"}</dd></div>
      <div><dt>Con error</dt><dd>${numero(uso?.con_error ?? 0)}</dd></div>
      <div><dt>Latencia media</dt><dd>${duracion(uso?.latencia_ms)}</dd></div>
    </dl>
    ${error && html`<p class="ayuda margen">Último error en la API: ${nombreError(error.tipo).toLowerCase()}, ${fechaHora(error.ts)}.</p>`}
  </section>`;
}

const tablaDeModelos = (modelos) =>
  html`<div class="desplazable"><table class="tabla compacta">
    <thead><tr><th>Función</th><th>Principal</th><th>Respaldo</th></tr></thead>
    <tbody>${Object.entries(modelos).map(([funcion, [principal, respaldo]]) => html`<tr><td>${FUNCIONES[funcion]}</td><td>${modelo(principal)}</td><td>${respaldo ? modelo(respaldo) : "Sin respaldo"}</td></tr>`)}</tbody>
  </table></div>`;

function modelo(referencia) {
  const corte = referencia.indexOf(":");
  return html`${nombreProveedor(referencia.slice(0, corte))}<span class="detalle">${referencia.slice(corte + 1)}</span>`;
}

const reglasDeRespaldo = ({ intentos, umbral_circuito: umbral, enfriamiento_s: pausa }) =>
  html`<ol class="cuerpo politica">
    <li>Un error pasajero (límite por minuto, servidor, red o tiempo agotado) se reintenta hasta completar ${cantidad(intentos, "intento")}.</li>
    <li>Un error definitivo (clave rechazada, cuota agotada, modelo inexistente) pasa de inmediato al respaldo.</li>
    <li>Tras ${cantidad(umbral, "fallo seguido", "fallos seguidos")}, el proveedor queda en pausa ${numero(pausa)} segundos y responde el respaldo.</li>
    <li>Al terminar la pausa se prueba con una llamada; si responde, vuelve a ser el principal.</li>
  </ol>`;

const tablaDeErrores = (errores) =>
  errores.length
    ? html`<div class="desplazable"><table class="tabla compacta">
        <thead><tr><th>Proveedor</th><th>Tipo</th><th class="numero">Veces</th><th>Último</th></tr></thead>
        <tbody>${errores.map((e) => html`<tr><td>${nombreProveedor(e.proveedor)}</td><td>${nombreError(e.tipo_error)}</td><td class="numero">${numero(e.cantidad)}</td><td>${fechaHora(e.ultimo)}</td></tr>`)}</tbody>
      </table></div>`
    : vacio("Sin errores en las últimas 24 horas");

const tablaDeLlamadas = (llamadas) =>
  llamadas.length
    ? html`<div class="desplazable alto-limitado"><table class="tabla compacta">
        <thead><tr><th>Hora</th><th>Origen</th><th>Proveedor</th><th>Resultado</th><th class="numero">Duración</th></tr></thead>
        <tbody>${llamadas.map(filaDeLlamada)}</tbody>
      </table></div>`
    : vacio("Sin llamadas a modelos");

const filaDeLlamada = (llamada) =>
  html`<tr>
    <td>${hora(llamada.ts)}</td>
    <td>${llamada.expediente_id ? html`<a href="${crearRuta("expediente", llamada.expediente_id)}">${llamada.expediente_id}</a>` : ORIGENES[llamada.origen]}<span class="detalle">${nombreOperacion(llamada.operacion)}</span></td>
    <td>${nombreProveedor(llamada.proveedor)}</td><td>${resultadoDeLlamada(llamada)}</td><td class="numero">${duracion(llamada.duracion_ms)}</td>
  </tr>`;
