/** Marco de la aplicación: navegación, búsqueda y usuario. */

import { html } from "../nucleo/html.js";
import { ICONOS, LOGO } from "./iconos.js";

const NAVEGACION = [
  { vista: "bandeja", nombre: "Bandeja" },
  { vista: "nuevo", nombre: "Nuevo expediente", permite: (usuario) => usuario.puede_operar },
  { vista: "asistente", nombre: "Asistente IA" },
  { vista: "indicadores", nombre: "Indicadores" },
  { vista: "plataforma", nombre: "Plataforma" },
  { vista: "cuentas", nombre: "Cuentas", permite: (usuario) => usuario.rol === "supervisor" },
];

export const marca = html`<div class="marca">${LOGO}<div><strong>Expediente Inteligente</strong><span>Banca de Consumo</span></div></div>`;

const enlace = ({ vista, nombre }, actual) =>
  html`<a href="#/${vista}" ${vista === actual && html`aria-current="page"`}>${ICONOS[vista]}<span>${nombre}</span></a>`;

export const marco = (usuario, vistaActual, busqueda) =>
  html`<div class="marco">
    <button class="saltar" data-accion="saltar">Saltar al contenido</button>
    <aside class="lateral">
      ${marca}
      <nav class="navegacion" aria-label="Principal">
        ${NAVEGACION.filter(({ permite }) => !permite || permite(usuario)).map((destino) => enlace(destino, vistaActual))}
      </nav>
      <div class="usuario">
        <strong>${usuario.nombre}</strong>
        <span>${[usuario.rol_nombre, usuario.equipo].filter(Boolean).join(", ")}</span>
        <div class="controles">
          <a class="boton chico" href="#/clave">Contraseña</a>
          <button class="boton chico" data-accion="salir">${ICONOS.salir}Salir</button>
        </div>
      </div>
    </aside>
    <div class="cuerpo-marco">
      <header class="barra-superior">
        <form class="buscar" data-accion="buscar" role="search">
          ${ICONOS.buscar}
          <input class="entrada" name="q" type="search" maxlength="60" placeholder="Buscar expediente o cliente" aria-label="Buscar expediente o cliente" value="${busqueda}" />
        </form>
      </header>
      <main id="vista" class="vista" tabindex="-1"></main>
    </div>
  </div>`;

/** Título de una vista, con una descripción y acciones opcionales. */
export const encabezado = (titulo, descripcion, acciones = null) =>
  html`<div class="encabezado">
    <div><h1>${titulo}</h1><p>${descripcion}</p></div>
    ${acciones && html`<div class="acciones">${acciones}</div>`}
  </div>`;
