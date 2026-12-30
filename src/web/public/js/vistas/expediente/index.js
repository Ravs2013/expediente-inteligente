/** Expediente: avance del pipeline en vivo, documentos, campos, reglas y decisión. */

import { insigniaEstado, enPipeline } from "../../componentes/etiquetas.js";
import { ICONOS } from "../../componentes/iconos.js";
import { riel, situacionDeEtapas } from "../../componentes/riel.js";
import { ErrorApi, escuchar, pedir, rutaDocumento, rutaExpediente } from "../../nucleo/api.js";
import { avisar, avisarError } from "../../nucleo/avisos.js";
import { Cronometro } from "../../nucleo/cronometro.js";
import { $, cada, conEnvio, delegar, esperar, pintar } from "../../nucleo/dom.js";
import { duracion, fecha, fechaHora, minutosYSegundos, monto, numero, relativo } from "../../nucleo/formato.js";
import { html } from "../../nucleo/html.js";
import { botonRevelar, columnaDeCampos, porRevisar } from "./campos.js";
import { selectorDeDocumentos, Visor } from "./documentos.js";
import { PESTANAS, pestanas } from "./panel.js";
import { leerValor, mostrarValor } from "./valores.js";

const ESPERA_RECARGA_MS = 350;
const ESPERA_RECONEXION_MS = 1500;

const ESTRUCTURA = html`<header class="cabecera-expediente" id="cabecera"></header>
  <div id="fallo"></div>
  <section class="panel avance">
    <div class="titulo"><h2>Pipeline</h2><span class="tenue" id="intento"></span><span class="reloj" id="reloj"></span></div>
    <div id="riel"></div>
  </section>
  <div class="mesa">
    <section class="panel"><div class="selector-documentos" id="documentos"></div><div class="visor" id="visor"></div></section>
    <section class="panel" id="campos"></section>
    <section class="panel"><div id="pestanas"></div><div id="contenido-panel" role="tabpanel"></div></section>
  </div>`;

export async function montar(raiz, contexto) {
  await new VistaExpediente(raiz, contexto).abrir();
}

class VistaExpediente {
  constructor(raiz, { argumento, signal, catalogos, usuario }) {
    Object.assign(this, { raiz, id: argumento, signal, catalogos, usuario });
    this.tipos = new Map(catalogos.tipos.map((tipo) => [tipo.clave, tipo]));
    this.eventos = [];
    this.pestana = "decision";
    this.editando = null;
    this.revelados = new Map(); // documento, o "solicitud", a sus valores sensibles consultados
    this.siguiendo = false;
  }

  async abrir() {
    this.expediente = await pedir(rutaExpediente(this.id), { signal: this.signal });
    this.documentoActivo = this.expediente.documentos.find(porRevisar)?.id;
    pintar(this.raiz, ESTRUCTURA);
    this.visor = new Visor($("#visor"), this.usuario.ve_datos_personales, this.signal);
    this.cronometro = new Cronometro().seguirVisibilidad(document, this.signal);
    delegar(this.raiz, "click", this.acciones(), this.signal);
    delegar(this.raiz, "submit", { corregir: (formulario) => this.corregir(formulario) }, this.signal);
    this.pintar();
    cada(1000, () => this.pintarRelojes(), this.signal);
    this.seguir().catch(avisarError);
  }

  // ------------------------------------------------------------------ actualización
  async recargar() {
    this.mostrar(await pedir(rutaExpediente(this.id), { signal: this.signal }));
  }

  mostrar(expediente) {
    this.expediente = expediente;
    this.pintar();
  }

  /** Agrupa en una sola recarga los eventos que llegan juntos. */
  recargarPronto() {
    clearTimeout(this.recarga);
    this.recarga = setTimeout(() => !this.signal.aborted && this.recargar().catch(avisarError), ESPERA_RECARGA_MS);
  }

  /** Sigue la línea de tiempo hasta que termine el pipeline; si se corta la conexión, continúa desde el último evento. */
  async seguir() {
    if (this.siguiendo) return;
    this.siguiendo = true;
    try {
      while (!(await this.leerFlujo())) await esperar(ESPERA_RECONEXION_MS, this.signal);
    } finally {
      this.siguiendo = false;
    }
  }

  /** Lee un flujo de eventos y devuelve true cuando el pipeline terminó. */
  async leerFlujo() {
    try {
      const desde = this.eventos.at(-1)?.id ?? 0;
      for await (const { tipo, datos } of escuchar(rutaExpediente(this.id, `/eventos?desde=${desde}`), { signal: this.signal })) {
        if (tipo === "fin") return true;
        if (tipo === "evento") this.agregarEvento(datos);
        else if (datos.estado !== this.expediente.estado) this.recargarPronto();
      }
    } catch (error) {
      if (error.name === "AbortError" || error instanceof ErrorApi) throw error;
    }
    return false;
  }

  agregarEvento(evento) {
    this.eventos.push(evento);
    this.pintarRiel();
    if (this.pestana === "eventos") this.pintarPanel();
    if (evento.estado !== "en_curso") this.recargarPronto();
  }

  // ------------------------------------------------------------------ pintado
  get documento() {
    const { documentos } = this.expediente;
    return documentos.find(({ id }) => id === this.documentoActivo) ?? documentos[0];
  }

  pintar() {
    const { expediente } = this;
    pintar($("#cabecera"), cabecera(expediente, this.catalogos, this.usuario, this.revelados.get("solicitud")));
    pintar($("#fallo"), fallo(expediente, this.eventos, this.usuario));
    $("#intento").textContent = expediente.intentos > 1 ? `Intento ${expediente.intentos}` : "";
    this.pintarRiel();
    this.pintarDocumento();
    this.pintarPanel();
    this.pintarRelojes();
  }

  pintarRiel() {
    pintar($("#riel"), riel(situacionDeEtapas(this.catalogos.etapas, this.expediente, this.eventos)));
  }

  pintarDocumento() {
    pintar($("#documentos"), selectorDeDocumentos(this.expediente.documentos, this.documento, this.tipos));
    this.visor.abrir(this.documento).catch(avisarError);
    this.pintarCampos();
  }

  pintarCampos() {
    const opciones = {
      tipos: this.tipos,
      editando: this.editando,
      revelados: this.revelados.get(this.documento.id) ?? new Map(),
      puedeOperar: this.usuario.puede_operar && this.expediente.estado !== "cerrado",
      procesando: enPipeline(this.expediente),
    };
    pintar($("#campos"), columnaDeCampos(this.documento, opciones));
  }

  pintarPanel() {
    pintar($("#pestanas"), pestanas(this.expediente, this.pestana));
    const { usuario, catalogos, eventos } = this;
    pintar($("#contenido-panel"), PESTANAS[this.pestana].contenido(this.expediente, { usuario, catalogos, eventos }));
  }

  pintarRelojes() {
    const { creado_en: inicio, procesado_en: fin } = this.expediente;
    const transcurrido = duracion(new Date(fin ?? Date.now()) - new Date(inicio));
    $("#reloj").textContent = fin ? `Completado en ${transcurrido}` : enPipeline(this.expediente) ? `En proceso hace ${transcurrido}` : "";
    const revision = $("#tiempo-revision");
    if (revision) revision.textContent = minutosYSegundos(this.cronometro.segundos);
  }

  // ------------------------------------------------------------------ acciones
  acciones() {
    return {
      abrirDocumento: ({ dataset }) => {
        this.documentoActivo = dataset.id;
        this.editando = null;
        this.pintarDocumento();
      },
      pestana: ({ dataset }) => {
        this.pestana = dataset.clave;
        this.pintarPanel();
        this.pintarRelojes();
      },
      editar: ({ dataset }) => {
        this.editando = dataset.clave;
        this.pintarCampos();
        $("#campos .editor [name=valor]").focus();
      },
      cancelarEdicion: () => {
        this.editando = null;
        this.pintarCampos();
      },
      revelar: ({ dataset }) => this.revelar(this.documento.id, dataset.clave),
      revelarDni: () => this.revelar("solicitud", "dni"),
      clasificar: ({ dataset }) => this.reclasificar(dataset.tipo),
      reintentar: () => this.reintentar(),
      decidir: ({ dataset }) => this.decidir(dataset.decision),
      reabrir: () => this.reabrir(),
      copiarMensaje: async () => {
        await navigator.clipboard.writeText($("#mensaje").textContent);
        avisar("Mensaje copiado.");
      },
    };
  }

  /** Muestra un dato enmascarado. La API registra la consulta en la auditoría. */
  async revelar(origen, clave) {
    const consulta = new URLSearchParams({ campo: clave, ...(origen !== "solicitud" && { documento_id: origen }) });
    const { valor } = await pedir(rutaExpediente(this.id, `/revelar?${consulta}`), { metodo: "POST" });
    if (!this.revelados.has(origen)) this.revelados.set(origen, new Map());
    this.revelados.get(origen).set(clave, mostrarValor(valor));
    this.pintar();
  }

  async corregir(formulario) {
    const { clave, tipo } = formulario.dataset;
    const cuerpo = { valor: leerValor(formulario.valor.value, tipo), motivo: formulario.motivo.value.trim() || null };
    const ruta = rutaDocumento(this.documento.id, `/campos/${encodeURIComponent(clave)}`);
    const expediente = await conEnvio(formulario, () => pedir(ruta, { metodo: "PUT", cuerpo }));
    this.editando = null;
    this.revelados.get(this.documento.id)?.delete(clave);
    this.mostrar(expediente);
    avisar("Campo corregido. Se recalcularon las reglas y la recomendación.");
  }

  async reclasificar(tipo) {
    await pedir(rutaDocumento(this.documento.id, "/tipo"), { metodo: "PUT", cuerpo: { tipo } });
    await this.reanudar("Documento clasificado. El procesador extraerá sus campos.");
  }

  async reintentar() {
    await pedir(rutaExpediente(this.id, "/reintentar"), { metodo: "POST" });
    await this.reanudar("El expediente volvió a la cola.");
  }

  async reanudar(mensaje) {
    avisar(mensaje);
    await this.recargar();
    this.seguir().catch(avisarError);
  }

  async decidir(accion) {
    const cuerpo = { accion, nota: $("#nota").value.trim() || null, segundos_revision: Math.round(this.cronometro.segundos) };
    this.mostrar(await pedir(rutaExpediente(this.id, "/decision"), { metodo: "POST", cuerpo }));
    avisar(`Expediente cerrado: ${this.catalogos.acciones[accion].toLowerCase()}.`);
  }

  async reabrir() {
    await pedir(rutaExpediente(this.id, "/reabrir"), { metodo: "POST" });
    this.cronometro.reiniciar();
    await this.recargar();
    avisar("Expediente reabierto.");
  }
}

// ------------------------------------------------------------------ plantillas
function cabecera(expediente, { procesos }, usuario, revelados) {
  const { nombre } = procesos.find(({ clave }) => clave === expediente.proceso);
  const dni = expediente.dni_enmascarado;
  return html`<div>
      <h1>${expediente.id} ${insigniaEstado(expediente.estado)}</h1>
      <p>${nombre} para <strong>${expediente.cliente ?? "cliente sin registrar"}</strong>${dni && html`, DNI ${revelados?.get("dni") ?? html`${dni}${usuario.puede_operar && botonDni}`}`}</p>
      <p class="tenue">${expediente.canal}, ${expediente.region}. Ingresó el ${fechaHora(expediente.creado_en)}.</p>
    </div>
    <dl class="datos">${datosDeLaSolicitud(expediente).map(([etiqueta, valor]) => html`<div><dt>${etiqueta}</dt><dd>${valor}</dd></div>`)}</dl>`;
}

const botonDni = botonRevelar("DNI", "dni", "revelarDni");

function datosDeLaSolicitud({ solicitud, ahorro_mensual: ahorro, cerrado_en: cierre, sla_vence: vence }) {
  const datos = [
    ["Monto solicitado", solicitud.monto && monto(solicitud.monto)],
    ["Plazo", solicitud.plazo_meses && `${numero(solicitud.plazo_meses)} meses`],
    ["Crédito", solicitud.credito],
    ["Saldo del crédito", solicitud.saldo_credito && monto(solicitud.saldo_credito)],
    ["Tarjeta", solicitud.tarjeta && `terminada en ${solicitud.tarjeta}`],
    ["Ahorro mensual estimado", ahorro && monto(ahorro)],
    ["SLA", cierre ? `cerrado el ${fecha(cierre)}` : vence && `vence ${relativo(vence)}`],
  ];
  return datos.filter(([, valor]) => valor);
}

function fallo({ error, estado }, eventos, usuario) {
  if (!error) return html``;
  const reintento = estado !== "error" && eventos.findLast((evento) => evento.estado === "reintento");
  return html`<div class="alerta-error" role="alert">
    <div>
      <strong>${error.mensaje}</strong>
      ${error.sugerencia && html`<p>${error.sugerencia}</p>`}
      ${reintento && html`<p>${reintento.mensaje}</p>`}
    </div>
    ${estado === "error" && usuario.puede_operar && html`<button class="boton" data-accion="reintentar">${ICONOS.reintentar}Reintentar</button>`}
  </div>`;
}
