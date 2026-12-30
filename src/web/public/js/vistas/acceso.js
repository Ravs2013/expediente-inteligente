/** Inicio de sesión. */

import { marca } from "../componentes/marco.js";
import { riel, situacionDeEtapas } from "../componentes/riel.js";
import { pedir } from "../nucleo/api.js";
import { $, conEnvio, delegar, pintar } from "../nucleo/dom.js";
import { html } from "../nucleo/html.js";
import { ir } from "../nucleo/rutas.js";
import { sesion } from "../nucleo/sesion.js";

const ETAPAS = [
  ["recepcion", "Recepción", "ok"],
  ["clasificacion", "Clasificación", "ok"],
  ["extraccion", "Extracción", "ok"],
  ["validacion", "Validación", "en_curso"],
  ["decision", "Decisión"],
  ["registro", "Registro"],
];

const recorrido = situacionDeEtapas(
  ETAPAS.map(([clave, nombre]) => ({ clave, nombre })),
  { estado: "procesando", etapas: ETAPAS.filter(([, , estado]) => estado).map(([etapa, , estado]) => ({ etapa, estado })) },
);

const pagina = (motivo) =>
  html`<div class="acceso">
    <section class="presentacion">
      ${marca}
      <div class="mensaje-acceso">
        <h1>Del documento del cliente a una decisión con evidencia</h1>
        <p>Lee los PDF, valida las reglas de cada producto y deja al analista solo las excepciones.</p>
      </div>
      ${riel(recorrido)}
    </section>
    <section class="ingreso">
      <form data-accion="ingresar">
        <h2>Ingresar</h2>
        ${motivo && html`<p class="nota">${motivo}</p>`}
        <label class="campo-formulario">Usuario<input class="entrada" name="usuario" autocomplete="username" autocapitalize="none" required autofocus /></label>
        <label class="campo-formulario">Contraseña<input class="entrada" name="clave" type="password" autocomplete="current-password" required /></label>
        <p class="mensaje-error" id="error-ingreso" role="alert"></p>
        <button class="boton principal" type="submit">Ingresar</button>
        <p class="ayuda">Si olvidaste tu contraseña, pide a tu supervisor que la restablezca.</p>
      </form>
    </section>
  </div>`;

export function montar(raiz, { signal }) {
  pintar(raiz, pagina(sesion.motivoDeCierre()));
  delegar(raiz, "submit", { ingresar }, signal);
}

async function ingresar(formulario) {
  const error = $("#error-ingreso");
  error.textContent = "";
  await conEnvio(formulario, async () => {
    try {
      sesion.iniciar(await pedir("/v1/sesion", { metodo: "POST", cuerpo: Object.fromEntries(new FormData(formulario)) }));
      ir("bandeja");
    } catch ({ message }) {
      error.textContent = message;
      formulario.clave.select();
    }
  });
}
