/** Ingreso de un expediente: datos de la solicitud y documentos PDF. */

import { vacio } from "../componentes/etiquetas.js";
import { ICONOS } from "../componentes/iconos.js";
import { encabezado } from "../componentes/marco.js";
import { pedir } from "../nucleo/api.js";
import { avisar } from "../nucleo/avisos.js";
import { $, conEnvio, delegar, pintar } from "../nucleo/dom.js";
import { numero } from "../nucleo/formato.js";
import { html } from "../nucleo/html.js";
import { ir } from "../nucleo/rutas.js";

const MB = 1024 * 1024;
const CANALES = ["Banca Móvil", "Agencia", "Banca por Internet", "Televentas", "Correo electrónico", "Web"];
const REGIONES = ["Lima", "Arequipa", "Callao", "Cusco", "Junín", "La Libertad", "Lambayeque", "Piura"];

const PRESTAMO = [
  { nombre: "monto", etiqueta: "Monto solicitado (S/)", tipo: "number" },
  { nombre: "plazo_meses", etiqueta: "Plazo (meses)", tipo: "number", paso: 1 },
];
const CAMPOS_POR_PROCESO = {
  prestamo_personal: PRESTAMO,
  compra_deuda: PRESTAMO,
  endoso_seguro: [
    { nombre: "credito", etiqueta: "Número de crédito", tipo: "text" },
    { nombre: "saldo_credito", etiqueta: "Saldo del crédito (S/)", tipo: "number" },
    { nombre: "plazo_restante_meses", etiqueta: "Plazo restante (meses)", tipo: "number", paso: 1 },
  ],
  reclamo: [{ nombre: "tarjeta", etiqueta: "Últimos 4 dígitos de la tarjeta", tipo: "text", patron: "\\d{4}" }],
};

export function montar(raiz, { signal, catalogos, usuario }) {
  if (!usuario.puede_operar) {
    pintar(raiz, vacio("Tu rol es de solo lectura", "Un analista o un supervisor puede ingresar expedientes."));
    return;
  }
  const { procesos, limites } = catalogos;
  let proceso = procesos[0];
  let archivos = [];

  pintar(
    raiz,
    html`${encabezado("Nuevo expediente", "Adjunta los PDF tal como los entregó el cliente. Cada archivo se verifica antes de entrar a la cola del procesador.")}
      <form class="ingreso-expediente" data-accion="crear">
        <section class="panel">
          <div class="cabeza"><h2>Solicitud</h2></div>
          <div class="cuerpo apilado">
            <div class="segmentos" role="group" aria-label="Proceso" id="procesos"></div>
            <p class="tenue" id="descripcion"></p>
            <div class="rejilla-formulario">
              ${campo({ nombre: "cliente", etiqueta: "Cliente", tipo: "text", ayuda: "Nombres y apellidos" })}
              ${campo({ nombre: "dni", etiqueta: "DNI", tipo: "text", patron: "\\d{8}", ayuda: "8 dígitos" })}
              ${lista("canal", "Canal", CANALES)} ${lista("region", "Región", REGIONES)}
            </div>
            <div class="rejilla-formulario" id="campos-proceso"></div>
          </div>
        </section>
        <section class="panel">
          <div class="cabeza"><h2>Documentos</h2></div>
          <div class="cuerpo apilado">
            <p class="tenue" id="requisitos"></p>
            <label class="zona-carga" id="zona">
              ${ICONOS.subir}<strong>Arrastra los PDF aquí o elígelos</strong>
              <span class="tenue">Hasta ${limites.documentos} archivos de ${limites.mb_por_documento} MB. También se aceptan escaneos.</span>
              <input class="solo-lector" type="file" accept="application/pdf,.pdf" multiple data-accion="elegir" />
            </label>
            <ul class="archivos" id="archivos"></ul>
          </div>
        </section>
        <div class="pie-formulario">
          <button class="boton principal" type="submit">Crear y procesar</button>
          <span class="tenue">Al crearlo verás el avance de cada etapa en vivo.</span>
        </div>
      </form>`,
  );

  function pintarProceso() {
    pintar(
      $("#procesos"),
      html`${procesos.map(({ clave, nombre }) => html`<button type="button" data-accion="proceso" data-clave="${clave}" aria-pressed="${String(clave === proceso.clave)}">${nombre}</button>`)}`,
    );
    $("#descripcion").textContent = proceso.descripcion;
    $("#requisitos").textContent = `Documentos que reconoce este proceso: ${proceso.documentos.join(", ").toLowerCase()}.`;
    pintar($("#campos-proceso"), html`${CAMPOS_POR_PROCESO[proceso.clave].map(campo)}`);
  }

  function pintarArchivos() {
    pintar(
      $("#archivos"),
      html`${archivos.map(
        ({ archivo, problema }, i) =>
          html`<li class="${problema && "invalido"}">
            ${ICONOS.documento}<span class="nombre">${archivo.name}</span><span class="peso">${problema ?? `${numero(archivo.size / 1024)} KB`}</span>
            <button class="boton texto chico" type="button" data-accion="quitar" data-i="${i}" aria-label="Quitar ${archivo.name}">Quitar</button>
          </li>`,
      )}`,
    );
  }

  function agregar(nuevos) {
    archivos = [...archivos, ...[...nuevos].map((archivo) => ({ archivo, problema: revisarArchivo(archivo, limites) }))];
    if (archivos.length > limites.documentos) avisar(`Se admiten ${limites.documentos} documentos por expediente: se omitieron los últimos.`, "error");
    archivos = archivos.slice(0, limites.documentos);
    pintarArchivos();
  }

  async function crear(formulario) {
    const validos = archivos.filter(({ problema }) => !problema);
    if (!validos.length) throw new Error("Adjunta al menos un documento PDF.");
    const datos = new FormData();
    datos.set("proceso", proceso.clave);
    for (const [nombre, valor] of new FormData(formulario)) if (valor.trim()) datos.set(nombre, valor.trim());
    validos.forEach(({ archivo }) => datos.append("archivos", archivo));
    const { id } = await conEnvio(formulario, () => pedir("/v1/expedientes", { metodo: "POST", formulario: datos }));
    avisar(`Expediente ${id} creado.`);
    ir("expediente", id);
  }

  const zona = $("#zona");
  const resaltar = (activa) => (evento) => {
    evento.preventDefault();
    zona.classList.toggle("activa", activa);
  };
  zona.addEventListener("dragover", resaltar(true), { signal });
  zona.addEventListener("dragleave", resaltar(false), { signal });
  zona.addEventListener("drop", (evento) => (resaltar(false)(evento), agregar(evento.dataTransfer.files)), { signal });

  delegar(
    raiz,
    "click",
    {
      proceso: ({ dataset }) => {
        proceso = procesos.find(({ clave }) => clave === dataset.clave);
        pintarProceso();
      },
      quitar: ({ dataset }) => {
        archivos.splice(Number(dataset.i), 1);
        pintarArchivos();
      },
    },
    signal,
  );
  delegar(
    raiz,
    "change",
    {
      elegir: (selector) => {
        agregar(selector.files);
        selector.value = "";
      },
    },
    signal,
  );
  delegar(raiz, "submit", { crear }, signal);
  pintarProceso();
}

const campo = ({ nombre, etiqueta, tipo, paso = "any", patron, ayuda }) =>
  html`<label class="campo-formulario">${etiqueta}
    <input class="entrada" name="${nombre}" type="${tipo}" placeholder="${ayuda}" ${tipo === "number" && html`min="0" step="${paso}"`} ${patron && html`pattern="${patron}" inputmode="numeric"`} />
  </label>`;

const lista = (nombre, etiqueta, opciones) =>
  html`<label class="campo-formulario">${etiqueta}<select class="entrada" name="${nombre}">${opciones.map((opcion) => html`<option>${opcion}</option>`)}</select></label>`;

/** Motivo por el que un archivo no se puede enviar, o null. */
function revisarArchivo({ name, type, size }, { mb_por_documento: maximo }) {
  if (type !== "application/pdf" && !name.toLowerCase().endsWith(".pdf")) return "No es un PDF";
  return size > maximo * MB ? `Supera ${maximo} MB` : null;
}
