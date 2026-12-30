/** Chat con el asistente IA: respuesta progresiva, fuentes, pasos del turno y valoración. */

import { legible, vacio } from "../componentes/etiquetas.js";
import { encabezado } from "../componentes/marco.js";
import { markdown } from "../componentes/markdown.js";
import { escuchar, pedir } from "../nucleo/api.js";
import { avisarError } from "../nucleo/avisos.js";
import { $, delegar, pintar } from "../nucleo/dom.js";
import { cantidad, duracion, numero } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";

const CLAVE_HILO = "hilo-asistente";
const MAX_CARACTERES = 2000;
const PASOS = {
  router: "Clasificación de la pregunta",
  data: "Consulta de expedientes e indicadores",
  knowledge: "Búsqueda en la base de conocimiento",
  synthesis: "Redacción con citas",
  verification: "Verificación con las fuentes",
};
const SUGERIDAS = [
  "¿Qué expedientes están observados y por qué?",
  "¿Cuál es el procesamiento directo por proceso este mes?",
  "¿Qué documentos se piden a un trabajador independiente?",
  "¿Los reclamos abiertos están dentro del plazo legal?",
  "¿Qué etapa del pipeline tarda más?",
];

/** Conversación de la pestaña; se conserva al cambiar de vista. */
let mensajes = [];

export async function montar(raiz, { signal, usuario }) {
  let ocupado = false;
  let pasos = new Set();

  pintar(
    raiz,
    html`${encabezado(
        "Asistente IA",
        "Pregunta por expedientes, indicadores o políticas. Cada respuesta cita sus fuentes y se verifica antes de mostrarse.",
        html`<button class="boton" data-accion="nueva">Nueva conversación</button>`,
      )}
      <div class="chat">
        <section class="panel conversacion">
          <div class="mensajes" id="mensajes" aria-live="polite"></div>
          <form class="redactor" data-accion="preguntar">
            <textarea class="entrada" name="pregunta" maxlength="${MAX_CARACTERES}" rows="1" placeholder="Escribe tu pregunta" aria-label="Pregunta" required></textarea>
            <button class="boton principal" type="submit">Enviar</button>
          </form>
        </section>
        <aside class="lateral-chat">
          <section class="panel"><div class="cabeza"><h2>Pasos del último turno</h2></div><ul class="cuerpo pasos" id="pasos"></ul></section>
          <section class="panel"><div class="cabeza"><h2>Preguntas frecuentes</h2></div>
            <div class="cuerpo sugeridas">${SUGERIDAS.map((pregunta) => html`<button data-accion="sugerida">${pregunta}</button>`)}</div>
          </section>
        </aside>
      </div>`,
  );

  function actualizar() {
    const contenedor = $("#mensajes");
    pintar(contenedor, mensajes.length ? html`${mensajes.map(mensaje)}` : vacio("Haz una pregunta sobre la operación", "Consulta los datos en vivo y las políticas de los procesos."));
    contenedor.scrollTop = contenedor.scrollHeight;
    pintar($("#pasos"), html`${Object.entries(PASOS).map(([clave, nombre]) => html`<li class="${pasos.has(clave) && "hecho"}">${nombre}</li>`)}`);
  }

  async function preguntar(texto) {
    if (ocupado || !texto.trim()) return;
    ocupado = true;
    pasos = new Set();
    const respuesta = { autor: "asistente", texto: "", estado: "Enviando la pregunta", citas: [] };
    mensajes.push({ autor: "usuario", texto: texto.trim() }, respuesta);
    actualizar();
    try {
      const cuerpo = { message: texto.trim(), thread_id: sessionStorage.getItem(CLAVE_HILO), debug: usuario.rol === "supervisor" };
      for await (const { tipo, datos } of escuchar("/v1/chat", { metodo: "POST", cuerpo, signal })) {
        aplicarEvento(respuesta, tipo, datos, pasos);
        actualizar();
      }
    } catch (error) {
      if (error.name === "AbortError") mensajes = mensajes.slice(0, -2);
      else respuesta.error = error.message;
    } finally {
      ocupado = false;
      respuesta.estado = null;
      if (!signal.aborted) actualizar();
    }
  }

  async function valorar(i, valor, comentario = null) {
    const respuesta = mensajes[i];
    await pedir("/v1/feedback", { metodo: "POST", cuerpo: { turn_id: respuesta.turno, rating: valor, comment: comentario } });
    respuesta.valoracion = valor;
    respuesta.comentada = comentario !== null || valor > 0;
    actualizar();
  }

  const formulario = $(".redactor");
  formulario.pregunta.addEventListener(
    "keydown",
    (evento) => {
      if (evento.key !== "Enter" || evento.shiftKey || evento.isComposing) return;
      evento.preventDefault();
      formulario.requestSubmit();
    },
    { signal },
  );
  delegar(
    raiz,
    "submit",
    {
      preguntar: ({ pregunta }) => {
        const texto = pregunta.value;
        if (!ocupado) pregunta.value = "";
        return preguntar(texto);
      },
      comentar: ({ dataset, comentario }) => valorar(dataset.i, -1, comentario.value.trim()),
    },
    signal,
  );
  delegar(
    raiz,
    "click",
    {
      sugerida: ({ textContent }) => preguntar(textContent),
      valorar: ({ dataset }) => valorar(dataset.i, Number(dataset.valor)),
      nueva: () => {
        if (ocupado) return;
        mensajes = [];
        sessionStorage.removeItem(CLAVE_HILO);
        actualizar();
      },
    },
    signal,
  );
  actualizar();
  if (!mensajes.length) await recuperar(signal).then(actualizar, avisarError);
}

/** Recupera la conversación de la pestaña después de recargar la página. */
async function recuperar(signal) {
  const hilo = sessionStorage.getItem(CLAVE_HILO);
  if (!hilo) return;
  const { messages } = await pedir(`/v1/threads/${hilo}/messages`, { signal });
  mensajes = messages.map(({ role, content }) => ({ autor: role === "user" ? "usuario" : "asistente", texto: content, citas: [] }));
}

function aplicarEvento(respuesta, tipo, datos, pasos) {
  switch (tipo) {
    case "start":
      sessionStorage.setItem(CLAVE_HILO, datos.thread_id);
      break;
    case "status":
      pasos.add(datos.step);
      respuesta.estado = datos.message;
      break;
    case "token":
      respuesta.estado = null;
      respuesta.texto += datos.text;
      break;
    case "citations":
      respuesta.citas = datos.citations;
      break;
    case "done":
      Object.assign(respuesta, { turno: datos.turn_id, latencia: datos.latency_ms, detalle: datos.debug });
      break;
    case "error":
      respuesta.error = datos.message;
  }
}

// ------------------------------------------------------------------ plantillas
const mensaje = ({ autor, texto, ...resto }, i) =>
  autor === "usuario"
    ? html`<div class="mensaje usuario">${texto}</div>`
    : html`<article class="mensaje asistente">
        ${markdown(texto)}
        ${resto.estado && html`<p class="estado-turno">${resto.estado}</p>`} ${resto.error && html`<p class="mensaje-error">${resto.error}</p>`}
        ${resto.citas.length > 0 && html`<ol class="fuentes">${resto.citas.map(({ n, titulo, ref }) => html`<li><span class="cita">${n}</span>${fuente(titulo, ref)}</li>`)}</ol>`}
        ${resto.turno && valoracion(resto, i)} ${resto.detalle && detalleDelTurno(resto.detalle)}
      </article>`;

const fuente = (titulo, ref) => (ref?.startsWith("https://") ? html`<a href="${ref}" target="_blank" rel="noopener noreferrer">${titulo}</a>` : titulo);

function valoracion({ valoracion: valor, comentada, latencia }, i) {
  if (valor && comentada) return html`<p class="ayuda">Gracias, tu valoración quedó registrada.</p>`;
  if (valor) {
    return html`<form class="comentario" data-accion="comentar" data-i="${i}">
      <input class="entrada" name="comentario" maxlength="1000" placeholder="¿Qué le faltó a la respuesta?" aria-label="Comentario" required />
      <button class="boton chico" type="submit">Enviar comentario</button>
    </form>`;
  }
  return html`<div class="valorar">
    <button class="boton chico" data-accion="valorar" data-i="${i}" data-valor="1">Útil</button>
    <button class="boton chico" data-accion="valorar" data-i="${i}" data-valor="-1">No útil</button>
    <span class="ayuda">${duracion(latencia)}</span>
  </div>`;
}

const detalleDelTurno = ({ intent, tool_calls: herramientas, usage, output_check: verificacion }) =>
  html`<details class="detalle-turno">
    <summary>Detalle del turno</summary>
    <dl class="datos">
      <div><dt>Intención</dt><dd>${legible(intent ?? "sin clasificar")}</dd></div>
      <div><dt>Herramientas</dt><dd>${herramientas.length ? herramientas.map(({ tool }) => legible(tool)).join(", ") : "Ninguna"}</dd></div>
      <div><dt>Fundamentación</dt><dd>${verificacion.fundamentacion ? `${verificacion.fundamentacion.score} de 5` : "No aplica"}</dd></div>
      <div><dt>Consumo</dt><dd>${cantidad(usage.input_tokens + usage.output_tokens, "token")}, USD ${numero(usage.cost_usd, 2)}</dd></div>
    </dl>
  </details>`;
