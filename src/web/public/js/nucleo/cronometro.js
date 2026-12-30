/** Mide el tiempo de revisión de un expediente. Solo corre mientras la pestaña está visible. */

export class Cronometro {
  #acumulado = 0;
  #desde;
  #ahora;

  constructor(ahora = () => performance.now()) {
    this.#ahora = ahora;
    this.#desde = ahora();
  }

  pausar() {
    if (this.#desde === null) return;
    this.#acumulado += this.#ahora() - this.#desde;
    this.#desde = null;
  }

  reanudar() {
    this.#desde ??= this.#ahora();
  }

  reiniciar() {
    this.#acumulado = 0;
    this.#desde = this.#ahora();
  }

  get segundos() {
    const enCurso = this.#desde === null ? 0 : this.#ahora() - this.#desde;
    return (this.#acumulado + enCurso) / 1000;
  }

  /** Pausa y reanuda según la visibilidad de la pestaña. */
  seguirVisibilidad(documento, signal) {
    documento.addEventListener("visibilitychange", () => (documento.hidden ? this.pausar() : this.reanudar()), { signal });
    return this;
  }
}
