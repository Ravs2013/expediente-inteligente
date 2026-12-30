/** Utilidades del DOM: consultas, pintado, delegación de eventos y tareas periódicas ligadas a una vista. */

import { avisarError } from "./avisos.js";
import { Html } from "./html.js";

const pintados = new WeakMap();

export const $ = (selector, raiz = document) => raiz.querySelector(selector);
export const $$ = (selector, raiz = document) => [...raiz.querySelectorAll(selector)];

/**
 * Reemplaza el contenido de un nodo con una plantilla. Si es igual al anterior no toca el DOM, para conservar el foco, la
 * selección y los documentos abiertos entre actualizaciones.
 */
export function pintar(nodo, contenido) {
  if (!(contenido instanceof Html)) throw new TypeError("pintar() espera una plantilla html`...`");
  if (pintados.get(nodo) === contenido.texto) return;
  nodo.innerHTML = contenido.texto;
  pintados.set(nodo, contenido.texto);
}

/**
 * Atiende un tipo de evento en toda la vista. El elemento con `data-accion="nombre"` ejecuta `acciones.nombre(elemento)`;
 * si la acción falla, se muestra el aviso. En los formularios se cancela el envío del navegador.
 */
export function delegar(raiz, tipo, acciones, signal) {
  raiz.addEventListener(
    tipo,
    async (evento) => {
      const elemento = evento.target.closest("[data-accion]");
      const accion = elemento && acciones[elemento.dataset.accion];
      if (!accion || (tipo === "submit") !== (elemento.tagName === "FORM")) return;
      if (tipo === "submit") evento.preventDefault();
      try {
        await accion(elemento, evento);
      } catch (error) {
        avisarError(error);
      }
    },
    { signal },
  );
}

/** Ejecuta una función cada `ms` mientras la pestaña esté visible y la vista siga abierta. */
export function cada(ms, funcion, signal) {
  const reloj = setInterval(() => {
    if (!document.hidden) funcion();
  }, ms);
  signal.addEventListener("abort", () => clearInterval(reloj), { once: true });
}

/** Espera interrumpible: se rechaza con AbortError si la vista se cierra. */
export function esperar(ms, signal) {
  return new Promise((resolver, rechazar) => {
    const reloj = setTimeout(resolver, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(reloj);
        rechazar(signal.reason);
      },
      { once: true },
    );
  });
}

/** Deshabilita los botones de envío de un formulario mientras se completa una tarea. */
export async function conEnvio(formulario, tarea) {
  const botones = $$("button[type=submit]", formulario);
  botones.forEach((boton) => (boton.disabled = true));
  try {
    return await tarea();
  } finally {
    botones.forEach((boton) => (boton.disabled = false));
  }
}
