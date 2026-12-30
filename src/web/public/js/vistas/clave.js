/** Cambio de la contraseña propia. Es obligatorio cuando la cuenta tiene una contraseña temporal. */

import { marca } from "../componentes/marco.js";
import { pedir } from "../nucleo/api.js";
import { avisar } from "../nucleo/avisos.js";
import { $, conEnvio, delegar, pintar } from "../nucleo/dom.js";
import { html } from "../nucleo/html.js";
import { ir } from "../nucleo/rutas.js";
import { sesion } from "../nucleo/sesion.js";

const LONGITUD_MINIMA = 12;

const pagina = ({ clave_temporal: temporal }) =>
  html`<div class="pagina-simple">
    <header>${marca}</header>
    <form class="panel formulario-breve" data-accion="cambiar">
      <h1>${temporal ? "Crea tu contraseña" : "Cambiar contraseña"}</h1>
      <p class="tenue">${temporal ? "Entraste con una contraseña temporal. Reemplázala para continuar." : "Al cambiarla se cierran tus demás sesiones."}</p>
      <label class="campo-formulario">Contraseña ${temporal ? "temporal" : "actual"}<input class="entrada" name="actual" type="password" autocomplete="current-password" required autofocus /></label>
      <label class="campo-formulario">Contraseña nueva
        <input class="entrada" name="nueva" type="password" autocomplete="new-password" minlength="${LONGITUD_MINIMA}" required aria-describedby="ayuda-clave" />
      </label>
      <p class="ayuda" id="ayuda-clave">Mínimo ${LONGITUD_MINIMA} caracteres. Una frase que recuerdes es mejor que símbolos sueltos.</p>
      <label class="campo-formulario">Repite la contraseña nueva<input class="entrada" name="repetida" type="password" autocomplete="new-password" required /></label>
      <p class="mensaje-error" id="error-clave" role="alert"></p>
      <div class="botones">
        <button class="boton principal" type="submit">Guardar contraseña</button>
        <button class="boton" type="button" data-accion="cancelar">${temporal ? "Salir" : "Cancelar"}</button>
      </div>
    </form>
  </div>`;

export function montar(raiz, { signal, usuario }) {
  pintar(raiz, pagina(usuario));
  delegar(raiz, "submit", { cambiar }, signal);
  delegar(raiz, "click", { cancelar: () => (usuario.clave_temporal ? sesion.cerrar() : history.back()) }, signal);
}

async function cambiar(formulario) {
  const error = $("#error-clave");
  const { actual, nueva, repetida } = Object.fromEntries(new FormData(formulario));
  error.textContent = nueva === repetida ? "" : "Las contraseñas nuevas no coinciden.";
  if (error.textContent) return;
  await conEnvio(formulario, async () => {
    try {
      sesion.iniciar(await pedir("/v1/sesion/clave", { metodo: "POST", cuerpo: { actual, nueva } }));
      avisar("Contraseña actualizada.");
      ir("bandeja");
    } catch ({ message }) {
      error.textContent = message;
    }
  });
}
