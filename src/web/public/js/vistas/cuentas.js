/** Administración de cuentas: alta, rol, equipo, baja y contraseñas temporales. Solo para supervisores. */

import { insignia, vacio } from "../componentes/etiquetas.js";
import { ICONOS } from "../componentes/iconos.js";
import { encabezado } from "../componentes/marco.js";
import { pedir } from "../nucleo/api.js";
import { avisar } from "../nucleo/avisos.js";
import { $, conEnvio, delegar, pintar } from "../nucleo/dom.js";
import { fechaHora } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";

const ROLES = [
  { clave: "analista", nombre: "Analista", permite: "ingresa expedientes, corrige campos y decide" },
  { clave: "supervisor", nombre: "Supervisor", permite: "además reabre expedientes y administra cuentas" },
  { clave: "auditor", nombre: "Auditor", permite: "solo lectura, con los datos personales enmascarados" },
];
const rutaCuenta = (usuario, resto = "") => `/v1/cuentas/${encodeURIComponent(usuario)}${resto}`;

export async function montar(raiz, { signal, usuario: actual }) {
  if (actual.rol !== "supervisor") {
    pintar(raiz, vacio("Vista reservada a supervisores", "Pide a tu supervisor los cambios de tu cuenta."));
    return;
  }
  let cuentas = [];
  pintar(
    raiz,
    html`${encabezado("Cuentas", "Cada persona entra con su propia cuenta: sus acciones quedan a su nombre en la auditoría.", html`<button class="boton principal" data-accion="nueva">Nueva cuenta</button>`)}
      <section class="panel" id="cuentas"></section>
      <dialog id="dialogo" aria-labelledby="titulo-dialogo"></dialog>`,
  );
  const dialogo = $("#dialogo");
  dialogo.addEventListener("close", () => pintar(dialogo, html``), { signal });
  const abrir = (contenido) => {
    pintar(dialogo, contenido);
    dialogo.showModal();
  };

  async function cargar() {
    ({ cuentas } = await pedir("/v1/cuentas", { signal }));
    pintar($("#cuentas"), tabla(cuentas));
  }

  async function guardar(formulario) {
    const { usuario } = formulario.dataset;
    const { activo, ...datos } = Object.fromEntries(new FormData(formulario));
    datos.equipo = datos.equipo.trim() || null;
    if (usuario) {
      await conEnvio(formulario, () => pedir(rutaCuenta(usuario), { metodo: "PUT", cuerpo: { ...datos, activo: activo === "si" } }));
      dialogo.close();
      avisar("Cuenta actualizada.");
    } else {
      const { cuenta, clave_temporal: clave } = await conEnvio(formulario, () => pedir("/v1/cuentas", { metodo: "POST", cuerpo: datos }));
      pintar(dialogo, claveTemporal(cuenta, clave));
    }
    await cargar();
  }

  async function restablecer({ dataset }) {
    const { cuenta, clave_temporal: clave } = await pedir(rutaCuenta(dataset.usuario, "/clave"), { metodo: "POST" });
    pintar(dialogo, claveTemporal(cuenta, clave));
    await cargar();
  }

  delegar(raiz, "submit", { guardar }, signal);
  delegar(
    raiz,
    "click",
    {
      nueva: () => abrir(formularioDeCuenta(null, actual)),
      editar: ({ dataset }) => abrir(formularioDeCuenta(cuentas.find(({ usuario }) => usuario === dataset.usuario), actual)),
      cerrar: () => dialogo.close(),
      restablecer,
      copiar: async () => {
        await navigator.clipboard.writeText($("#clave-temporal").textContent);
        avisar("Contraseña temporal copiada.");
      },
    },
    signal,
  );
  await cargar();
}

const tabla = (cuentas) =>
  html`<div class="desplazable"><table class="tabla">
    <thead><tr><th>Usuario</th><th>Nombre y equipo</th><th>Rol</th><th>Situación</th><th>Último acceso</th><th><span class="solo-lector">Acciones</span></th></tr></thead>
    <tbody>
      ${cuentas.map(
        (cuenta) => html`<tr>
          <td><span class="identificador">${cuenta.usuario}</span></td>
          <td>${cuenta.nombre}<span class="detalle">${cuenta.equipo}</span></td>
          <td>${cuenta.rol_nombre}</td>
          <td>${situacion(cuenta)}</td>
          <td>${cuenta.ultimo_acceso ? fechaHora(cuenta.ultimo_acceso) : "Nunca"}</td>
          <td class="numero"><button class="boton chico" data-accion="editar" data-usuario="${cuenta.usuario}">Editar</button></td>
        </tr>`,
      )}
    </tbody>
  </table></div>`;

function situacion({ activo, clave_temporal: temporal }) {
  if (!activo) return insignia("Inactiva", "neutra");
  return temporal ? insignia("Contraseña temporal", "alerta") : insignia("Activa", "ok");
}

function formularioDeCuenta(cuenta, { usuario: propia }) {
  const esPropia = cuenta?.usuario === propia;
  return html`<form class="formulario-breve" data-accion="guardar" data-usuario="${cuenta?.usuario}">
    <h2 id="titulo-dialogo">${cuenta ? `Editar ${cuenta.usuario}` : "Nueva cuenta"}</h2>
    ${!cuenta && html`<label class="campo-formulario">Usuario<input class="entrada" name="usuario" pattern="[a-z0-9][a-z0-9._\\-]{2,39}" placeholder="nombre.apellido" autocapitalize="none" required /></label>`}
    <label class="campo-formulario">Nombre<input class="entrada" name="nombre" minlength="2" maxlength="80" value="${cuenta?.nombre}" required /></label>
    <label class="campo-formulario">Equipo<input class="entrada" name="equipo" maxlength="60" value="${cuenta?.equipo}" placeholder="Opcional" /></label>
    <fieldset class="campo-formulario">
      <legend>Rol</legend>
      ${ROLES.map(({ clave, nombre, permite }) => html`<label class="opcion"><input type="radio" name="rol" value="${clave}" ${clave === (cuenta?.rol ?? "analista") && "checked"} ${esPropia && clave !== "supervisor" && "disabled"} /><span><strong>${nombre}</strong>: ${permite}</span></label>`)}
    </fieldset>
    ${cuenta && html`<label class="opcion"><input type="checkbox" name="activo" value="si" ${cuenta.activo && "checked"} ${esPropia && "disabled"} /><span>Puede ingresar</span></label>`}
    ${esPropia && html`<input type="hidden" name="activo" value="si" />`}
    <div class="botones">
      <button class="boton principal" type="submit">${cuenta ? "Guardar cambios" : "Crear cuenta"}</button>
      <button class="boton" type="button" data-accion="cerrar">Cancelar</button>
      ${cuenta && !esPropia && html`<button class="boton texto" type="button" data-accion="restablecer" data-usuario="${cuenta.usuario}">Restablecer contraseña</button>`}
    </div>
  </form>`;
}

const claveTemporal = ({ usuario, nombre }, clave) =>
  html`<div class="formulario-breve">
    <h2 id="titulo-dialogo">Contraseña temporal de ${nombre}</h2>
    <p>Entrégala a <strong>${usuario}</strong> por un medio seguro. Se muestra una sola vez y deberá cambiarla al ingresar.</p>
    <div class="clave-temporal"><code id="clave-temporal">${clave}</code><button class="boton chico" data-accion="copiar">${ICONOS.copiar}Copiar</button></div>
    <div class="botones"><button class="boton principal" data-accion="cerrar">Listo</button></div>
  </div>`;
