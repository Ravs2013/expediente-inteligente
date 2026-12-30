/** Columna lateral: decisión, reglas, línea de tiempo y llamadas a modelos. */

import { ACCIONES, DECISIONES, enPipeline, insignia, nombreOperacion, nombreProveedor, resultadoDeLlamada, vacio } from "../../componentes/etiquetas.js";
import { ICONOS } from "../../componentes/iconos.js";
import { duracion, fechaHora, hora } from "../../nucleo/formato.js";
import { html } from "../../nucleo/html.js";

const ORDEN_REGLAS = ["falla", "alerta", "ok", "na"];
const ORIGENES = { revision: "Revisión humana", sistema: "Sistema" };
const ACCIONES_VISIBLES = 6;

export const PESTANAS = {
  decision: { nombre: "Decisión", contar: () => 0, contenido: decision },
  reglas: { nombre: "Reglas", contar: (expediente) => expediente.reglas.filter(({ estado }) => estado === "falla" || estado === "alerta").length, contenido: reglas },
  eventos: { nombre: "Eventos", contar: () => 0, contenido: eventos },
  modelos: { nombre: "Modelos", contar: ({ llamadas }) => llamadas.length, contenido: modelos },
};

export const pestanas = (expediente, activa) =>
  html`<div class="pestanas" role="tablist">
    ${Object.entries(PESTANAS).map(
      ([clave, { nombre, contar }]) =>
        html`<button role="tab" data-accion="pestana" data-clave="${clave}" aria-selected="${String(clave === activa)}" aria-controls="contenido-panel">
          ${nombre}${contar(expediente) > 0 && html`<span class="cuenta">${contar(expediente)}</span>`}
        </button>`,
    )}
  </div>`;

// ------------------------------------------------------------------ decisión
function decision(expediente, { usuario, catalogos }) {
  const { decision: recomendacion, estado } = expediente;
  if (!recomendacion) return vacio(estado === "error" ? "El pipeline no llegó a la decisión" : "La recomendación aparece al terminar la validación");
  const { nivel, titulo, texto, resultado, mensaje_titulo: tituloMensaje, mensaje_texto: mensaje } = recomendacion;
  return html`<section class="decision ${nivel}">
      ${insignia(resultado, nivel)}
      <h3>${titulo}</h3><p>${texto}</p>
      ${estado === "cerrado" ? cierre(expediente, usuario, catalogos) : usuario.puede_operar && !enPipeline(expediente) && estado !== "error" && botonesDeDecision(recomendacion.acciones)}
    </section>
    ${mensaje &&
    html`<section class="borrador">
      <header><h3>${tituloMensaje}</h3><button class="boton chico" data-accion="copiarMensaje">${ICONOS.copiar}Copiar</button></header>
      <pre id="mensaje">${mensaje}</pre>
    </section>`}
    ${expediente.acciones.length > 0 && auditoria(expediente.acciones)}`;
}

const botonesDeDecision = (acciones) =>
  html`<div class="decidir">
    <textarea class="entrada" id="nota" maxlength="1000" placeholder="Nota para el expediente (opcional)" aria-label="Nota para el expediente"></textarea>
    <div class="botones">
      ${acciones.map((accion, i) => html`<button class="boton ${i === 0 && "principal"}" type="button" data-accion="decidir" data-decision="${accion}">${DECISIONES[accion]}</button>`)}
    </div>
    <p class="ayuda">Se registra tu tiempo de revisión: <span id="tiempo-revision"></span></p>
  </div>`;

const cierre = ({ decision_final: accion, decidido_por: persona, decidido_en: momento, nota_final: nota }, usuario, catalogos) =>
  html`<div class="cierre"><strong>${catalogos.acciones[accion]}</strong> por ${persona}, ${fechaHora(momento)}${nota && html`<p>${nota}</p>`}</div>
    ${usuario.rol === "supervisor" && html`<button class="boton chico" data-accion="reabrir">Reabrir expediente</button>`}`;

const auditoria = (acciones) =>
  html`<section class="auditoria">
    <h3>Auditoría</h3>
    <ul>${acciones.slice(-ACCIONES_VISIBLES).reverse().map(({ ts, usuario_nombre: nombre, accion }) => html`<li><time>${fechaHora(ts)}</time> ${nombre} ${ACCIONES[accion]}</li>`)}</ul>
  </section>`;

// ------------------------------------------------------------------ reglas
function reglas({ reglas: evaluadas }) {
  if (!evaluadas.length) return vacio("Las reglas se evalúan después de la extracción");
  const grupos = Map.groupBy(evaluadas, ({ grupo }) => grupo);
  const porGravedad = (a, b) => ORDEN_REGLAS.indexOf(a.estado) - ORDEN_REGLAS.indexOf(b.estado);
  return html`<div class="reglas">
    ${[...grupos].map(([grupo, lista]) => html`<h3>${grupo}</h3><ul>${lista.toSorted(porGravedad).map(regla)}</ul>`)}
  </div>`;
}

const regla = ({ estado, nombre, detalle, norma }) =>
  html`<li class="${estado}">
    <span class="icono">${ICONOS[estado]}</span>
    <div><strong>${nombre}</strong><p>${detalle}</p>${norma && html`<p class="norma">${norma}</p>`}</div>
  </li>`;

// ------------------------------------------------------------------ línea de tiempo
function eventos(expediente, { eventos: lista, catalogos }) {
  if (!lista.length) return vacio("Sin eventos todavía");
  const nombres = { ...ORIGENES, ...Object.fromEntries(catalogos.etapas.map(({ clave, nombre }) => [clave, nombre])) };
  return html`<ol class="linea-tiempo" reversed>${lista.toReversed().map((evento) => filaDeEvento(evento, nombres))}</ol>`;
}

const filaDeEvento = ({ ts, estado, etapa, mensaje, duracion_ms: ms, detalle }, nombres) =>
  html`<li class="${estado}">
    <time>${hora(ts)}</time><i></i>
    <div>
      <span class="origen">${nombres[etapa]}${ms > 0 && `, ${duracion(ms)}`}</span>
      <p>${mensaje}</p>
      ${detalle?.sugerencia && html`<p class="sugerencia">${detalle.sugerencia}</p>`}
    </div>
  </li>`;

// ------------------------------------------------------------------ llamadas a modelos
function modelos({ llamadas }) {
  if (!llamadas.length) return vacio("Sin llamadas a modelos registradas");
  return html`<ol class="llamadas">${llamadas.map(filaDeLlamada)}</ol>
    <p class="ayuda margen">Un error pasajero se reintenta con el mismo proveedor antes de pasar al respaldo.</p>`;
}

const filaDeLlamada = (llamada) =>
  html`<li>
    <time>${hora(llamada.ts)}</time>
    <strong>${nombreOperacion(llamada.operacion)} con ${nombreProveedor(llamada.proveedor)}</strong>
    <span class="tenue">${duracion(llamada.duracion_ms)}</span>
    <p>${llamada.modelo}${llamada.intento > 1 && `, intento ${llamada.intento}`}</p>
    <p>${resultadoDeLlamada(llamada)}</p>
    ${llamada.espera_ms > 0 && html`<p>Nuevo intento en ${duracion(llamada.espera_ms)}</p>`}
  </li>`;
