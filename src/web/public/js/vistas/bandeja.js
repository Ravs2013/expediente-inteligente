/** Bandeja de expedientes: conteo por situación, filtros y tabla que se actualiza sola. */

import { ESTADOS, enPipeline, insigniaEstado, nombreError, vacio } from "../componentes/etiquetas.js";
import { ICONOS } from "../componentes/iconos.js";
import { encabezado } from "../componentes/marco.js";
import { rielResumido, situacionResumida } from "../componentes/riel.js";
import { pedir } from "../nucleo/api.js";
import { avisarError } from "../nucleo/avisos.js";
import { $, cada, delegar, pintar } from "../nucleo/dom.js";
import { cantidad, fechaHora, monto, numero, relativo } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";
import { crearRuta, fijarParametros, ir } from "../nucleo/rutas.js";

const INTERVALO_MS = 4000;
const LIMITE_API = 100;
const SLA_EN_RIESGO_MS = 24 * 60 * 60 * 1000;
const CERRADO = "cerrado";

/** Situaciones de la franja superior; cada una agrupa uno o más estados. */
const GRUPOS = [
  { clave: "abiertos", nombre: "Abiertos", tono: "azul", estados: Object.keys(ESTADOS).filter((estado) => estado !== CERRADO) },
  { clave: "en-proceso", nombre: "En proceso", tono: "naranja", estados: ["recibido", "procesando"] },
  { clave: "listos", nombre: "Listos para evaluación", tono: "ok", estados: ["listo"] },
  { clave: "observados", nombre: "Observados al cliente", tono: "alerta", estados: ["observado"] },
  { clave: "revision", nombre: "En revisión o derivados", tono: "info", estados: ["en_revision", "derivado"] },
  { clave: "error", nombre: "Con error", tono: "falla", estados: ["error"] },
];
const OTROS_GRUPOS = [
  { clave: "cerrados", nombre: "Cerrados", estados: [CERRADO] },
  { clave: "todos", nombre: "Todos", estados: [] },
];

export async function montar(raiz, { parametros, signal, catalogos, usuario }) {
  const filtro = { grupo: parametros.get("grupo") || "abiertos", proceso: parametros.get("proceso") || "", q: parametros.get("q") || "" };
  const nombresDeProceso = Object.fromEntries(catalogos.procesos.map(({ clave, nombre }) => [clave, nombre]));

  pintar(
    raiz,
    html`${encabezado(
        "Bandeja de expedientes",
        "Cada expediente avanza solo por el pipeline. Tu trabajo empieza en los observados, las revisiones y los errores.",
        usuario.puede_operar && html`<a class="boton principal" href="#/nuevo">${ICONOS.nuevo}Nuevo expediente</a>`,
      )}
      <div class="franja" id="franja" role="group" aria-label="Situación"></div>
      <section class="panel">
        <div class="filtros">
          <select class="entrada" data-accion="filtrar" name="proceso" aria-label="Proceso">
            <option value="">Todos los procesos</option>
            ${catalogos.procesos.map(({ clave, nombre }) => html`<option value="${clave}" ${clave === filtro.proceso && "selected"}>${nombre}</option>`)}
          </select>
          <select class="entrada" data-accion="filtrar" name="grupo" aria-label="Situación">
            ${[...GRUPOS, ...OTROS_GRUPOS].map(({ clave, nombre }) => html`<option value="${clave}" ${clave === filtro.grupo && "selected"}>${nombre}</option>`)}
          </select>
          ${filtro.q && html`<span class="filtro-activo">Búsqueda: ${filtro.q}<button class="boton texto chico" data-accion="limpiar">Quitar</button></span>`}
          <span class="total" id="total"></span>
        </div>
        <div id="tabla">${vacio("Cargando la bandeja")}</div>
      </section>`,
  );

  async function cargar() {
    const grupo = [...GRUPOS, ...OTROS_GRUPOS].find(({ clave }) => clave === filtro.grupo) ?? GRUPOS[0];
    const consulta = new URLSearchParams(grupo.estados.map((estado) => ["estado", estado]));
    if (filtro.proceso) consulta.set("proceso", filtro.proceso);
    if (filtro.q) consulta.set("q", filtro.q);
    const [{ expedientes }, resumen] = await Promise.all([pedir(`/v1/expedientes?${consulta}`, { signal }), pedir("/v1/expedientes/resumen", { signal })]);
    pintar($("#franja"), franja(resumen.por_estado, grupo.clave));
    pintar($("#total"), html`${expedientes.length === LIMITE_API ? `Los ${LIMITE_API} más recientes` : cantidad(expedientes.length, "expediente")}`);
    pintar($("#tabla"), expedientes.length ? tabla(expedientes, nombresDeProceso, catalogos.etapas) : sinResultados(filtro, usuario));
  }

  async function filtrar(cambios) {
    Object.assign(filtro, cambios);
    $("select[name=grupo]").value = filtro.grupo;
    fijarParametros("bandeja", filtro);
    await cargar();
  }

  const acciones = {
    situacion: ({ dataset }) => filtrar({ grupo: dataset.grupo }),
    abrir: ({ dataset }) => ir("expediente", dataset.id),
    limpiar: () => ir("bandeja", "", { ...filtro, q: "" }),
  };
  delegar(raiz, "click", acciones, signal);
  delegar(raiz, "change", { filtrar: ({ name, value }) => filtrar({ [name]: value }) }, signal);
  await cargar();
  cada(INTERVALO_MS, () => cargar().catch(avisarError), signal);
}

const franja = (porEstado, activo) =>
  html`${GRUPOS.map(
    ({ clave, nombre, tono, estados }) =>
      html`<button data-accion="situacion" data-grupo="${clave}" aria-pressed="${String(clave === activo)}">
        <span class="valor">${numero(estados.reduce((total, estado) => total + (porEstado[estado] ?? 0), 0))}</span><span class="rotulo ${tono}">${nombre}</span>
      </button>`,
  )}`;

const sinResultados = ({ grupo, proceso, q }, usuario) =>
  grupo === "abiertos" && !proceso && !q
    ? vacio("No hay expedientes abiertos", "Los nuevos aparecen aquí apenas se ingresan.", usuario.puede_operar && html`<a class="boton principal" href="#/nuevo">Nuevo expediente</a>`)
    : vacio("Ningún expediente coincide", "Cambia los filtros o busca por número de expediente o cliente.");

const tabla = (expedientes, procesos, etapas) =>
  html`<div class="desplazable"><table class="tabla">
    <thead>
      <tr>
        <th>Expediente</th><th>Proceso y cliente</th><th>Pipeline</th><th>Estado y recomendación</th>
        <th class="numero">Documentos</th><th class="numero">Monto</th><th>SLA</th><th>Ingreso</th>
      </tr>
    </thead>
    <tbody>${expedientes.map((expediente) => fila(expediente, procesos, etapas))}</tbody>
  </table></div>`;

const fila = (e, procesos, etapas) =>
  html`<tr class="enlazada" data-accion="abrir" data-id="${e.id}">
    <td><a class="identificador" href="${crearRuta("expediente", e.id)}">${e.id}</a><span class="detalle">${e.canal}</span></td>
    <td>${procesos[e.proceso]}<span class="detalle">${e.cliente ?? "Sin cliente"}</span></td>
    <td>${rielResumido(situacionResumida(etapas, e))}<span class="detalle">${avance(e, etapas)}</span></td>
    <td>${insigniaEstado(e.estado)}<span class="detalle">${e.recomendacion}</span></td>
    <td class="numero">${numero(e.documentos)}</td>
    <td class="numero">${monto(e.monto)}</td>
    <td class="plazo ${enRiesgo(e) && "riesgo"}">${e.cerrado_en ? "Cerrado" : relativo(e.sla_vence)}</td>
    <td>${fechaHora(e.creado_en)}</td>
  </tr>`;

function avance(expediente, etapas) {
  if (expediente.estado === "error") return nombreError(expediente.tipo_error);
  if (expediente.estado === "recibido") return "Esperando al procesador";
  return enPipeline(expediente) ? etapas.find(({ clave }) => clave === expediente.etapa_actual)?.nombre : "Completo";
}

const enRiesgo = ({ sla_vence: vence, cerrado_en: cerrado }) => Boolean(vence) && !cerrado && new Date(vence) - Date.now() < SLA_EN_RIESGO_MS;
