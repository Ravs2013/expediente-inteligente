/** Entrada de la aplicación: enrutador y marco común. */

import { vacio } from "./componentes/etiquetas.js";
import { marco } from "./componentes/marco.js";
import { pedir } from "./nucleo/api.js";
import { avisarError } from "./nucleo/avisos.js";
import { $, delegar, pintar } from "./nucleo/dom.js";
import { html } from "./nucleo/html.js";
import { ir, leerRuta } from "./nucleo/rutas.js";
import { sesion } from "./nucleo/sesion.js";

/** Vistas de la aplicación. `menu` es la opción que se marca y `libre`, las que no usan el marco. */
const VISTAS = {
  acceso: { titulo: "Ingresar", cargar: () => import("./vistas/acceso.js"), libre: true },
  clave: { titulo: "Contraseña", cargar: () => import("./vistas/clave.js"), libre: true },
  bandeja: { titulo: "Bandeja", cargar: () => import("./vistas/bandeja.js") },
  nuevo: { titulo: "Nuevo expediente", cargar: () => import("./vistas/nuevo.js") },
  expediente: { titulo: "Expediente", cargar: () => import("./vistas/expediente/index.js"), menu: "bandeja" },
  asistente: { titulo: "Asistente IA", cargar: () => import("./vistas/asistente.js") },
  indicadores: { titulo: "Indicadores", cargar: () => import("./vistas/indicadores.js") },
  plataforma: { titulo: "Plataforma", cargar: () => import("./vistas/plataforma.js") },
  cuentas: { titulo: "Cuentas", cargar: () => import("./vistas/cuentas.js") },
};

const app = $("#app");
let vistaAbierta = new AbortController();
let catalogos = null;

/** Vista que corresponde a la sesión: sin ella, el ingreso; con contraseña temporal, su cambio. */
function vistaPermitida(vista) {
  if (!sesion.usuario) return "acceso";
  if (sesion.usuario.clave_temporal) return "clave";
  return vista in VISTAS && vista !== "acceso" ? vista : "bandeja";
}

async function abrirVista() {
  vistaAbierta.abort(new DOMException("La vista se cerró", "AbortError"));
  vistaAbierta = new AbortController();
  const { signal } = vistaAbierta;
  const { vista, argumento, parametros } = leerRuta(location.hash);
  const nombre = vistaPermitida(vista);
  if (nombre !== vista) {
    ir(nombre);
    return;
  }

  const { titulo, cargar, menu = nombre, libre = false } = VISTAS[nombre];
  document.title = `${argumento || titulo} | Expediente Inteligente`;
  pintar(app, libre ? html`<main id="vista"></main>` : marco(sesion.usuario, menu, parametros.get("q") ?? ""));
  $("[aria-current=page]")?.scrollIntoView({ block: "nearest", inline: "center" }); // en pantallas angostas el menú se desplaza
  const raiz = $("#vista");
  try {
    const [modulo] = await Promise.all([cargar(), libre || cargarCatalogos(signal)]);
    if (signal.aborted) return;
    await modulo.montar(raiz, { argumento, parametros, signal, catalogos, usuario: sesion.usuario });
  } catch (error) {
    if (signal.aborted) return;
    console.error(error);
    pintar(raiz, vacio("No se pudo abrir esta vista", error.message, html`<button class="boton" data-accion="recargar">Volver a intentar</button>`));
  }
}

async function cargarCatalogos(signal) {
  catalogos ??= await pedir("/v1/catalogos", { signal });
}

delegar(app, "click", { salir: () => sesion.cerrar(), saltar: () => $("#vista").focus(), recargar: () => location.reload() });
delegar(app, "submit", { buscar: (formulario) => ir("bandeja", "", { grupo: "todos", q: formulario.q.value.trim() }) });
window.addEventListener("hashchange", () => abrirVista().catch(avisarError));
abrirVista().catch(avisarError);
