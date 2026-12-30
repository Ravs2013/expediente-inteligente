/**
 * Plantillas HTML con escape automático.
 *
 * html`<p>${texto}</p>` escapa cada valor interpolado; solo pasa sin escapar el resultado de otra plantilla. Los arreglos se
 * concatenan, y null, undefined, true y false no escriben nada, de modo que `condicion && html`...`` funciona.
 */

const ENTIDADES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Marcado que ya es seguro. Solo lo crean `html` y `seguro`. */
export class Html {
  constructor(texto) {
    this.texto = texto;
  }

  toString() {
    return this.texto;
  }
}

export function escapar(valor) {
  return String(valor).replace(/[&<>"']/g, (caracter) => ENTIDADES[caracter]);
}

function interpolar(valor) {
  if (valor == null || typeof valor === "boolean") return "";
  if (valor instanceof Html) return valor.texto;
  if (Array.isArray(valor)) return valor.map(interpolar).join("");
  return escapar(valor);
}

export function html(partes, ...valores) {
  return new Html(partes.reduce((texto, parte, i) => texto + interpolar(valores[i - 1]) + parte));
}

/** Declara seguro un marcado constante del propio código (íconos). Nunca se usa con datos. */
export function seguro(texto) {
  return new Html(texto);
}
