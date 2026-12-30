/** Columna de documentos: selector y visor del PDF original. */

import { vacio } from "../../componentes/etiquetas.js";
import { pedirArchivo, rutaDocumento } from "../../nucleo/api.js";
import { pintar } from "../../nucleo/dom.js";
import { html } from "../../nucleo/html.js";
import { porRevisar } from "./campos.js";

function nombreDeDocumento({ tipo, estado }, tipos) {
  if (estado === "invalido") return "No procesable";
  return tipo ? (tipos.get(tipo)?.nombre ?? "No reconocido") : "Por clasificar";
}

export const selectorDeDocumentos = (documentos, activo, tipos) =>
  html`${documentos.map(
    (documento) =>
      html`<button data-accion="abrirDocumento" data-id="${documento.id}" aria-pressed="${String(documento.id === activo?.id)}">
        <strong>${nombreDeDocumento(documento, tipos)}</strong><span>${documento.nombre_archivo}</span>
        ${porRevisar(documento) && html`<span class="pendiente">Por revisar</span>`}
      </button>`,
  )}`;

/** Muestra un PDF a la vez y libera el anterior. Cada apertura queda en la auditoría del expediente. */
export class Visor {
  #nodo;
  #puedeVer;
  #signal;
  #documento = null;
  #url = null;

  constructor(nodo, puedeVer, signal) {
    this.#nodo = nodo;
    this.#puedeVer = puedeVer;
    this.#signal = signal;
    signal.addEventListener("abort", () => this.#liberar(), { once: true });
  }

  async abrir(documento) {
    if (documento.id === this.#documento) return;
    this.#documento = documento.id;
    this.#liberar();
    if (!this.#puedeVer) {
      pintar(this.#nodo, vacio("Documento original restringido", "Tu rol revisa los datos extraídos y las reglas, con los datos personales enmascarados."));
      return;
    }
    if (documento.estado === "invalido") {
      pintar(this.#nodo, vacio("Este archivo no se puede mostrar", documento.error?.mensaje));
      return;
    }
    pintar(this.#nodo, vacio("Abriendo el PDF"));
    const archivo = await pedirArchivo(rutaDocumento(documento.id, "/pdf"), { signal: this.#signal });
    if (documento.id !== this.#documento) return; // se eligió otro mientras se descargaba
    this.#url = URL.createObjectURL(archivo);
    pintar(this.#nodo, html`<iframe title="${documento.nombre_archivo}" src="${this.#url}#toolbar=0&view=FitH"></iframe>`);
  }

  #liberar() {
    if (this.#url) URL.revokeObjectURL(this.#url);
    this.#url = null;
  }
}
