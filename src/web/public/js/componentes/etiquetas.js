/** Nombres visibles de los valores de la API y la insignia de estado. */

import { html } from "../nucleo/html.js";

/** Estados del expediente: texto e intención visual. */
export const ESTADOS = {
  recibido: { nombre: "En cola", tono: "info" },
  procesando: { nombre: "Procesando", tono: "info", activo: true },
  listo: { nombre: "Listo para evaluación", tono: "ok" },
  observado: { nombre: "Observado al cliente", tono: "alerta" },
  en_revision: { nombre: "En revisión", tono: "info" },
  derivado: { nombre: "Derivado", tono: "ok" },
  cerrado: { nombre: "Cerrado", tono: "neutra" },
  error: { nombre: "Error", tono: "falla" },
};
export const EN_PIPELINE = ["recibido", "procesando"];
export const enPipeline = (expediente) => EN_PIPELINE.includes(expediente.estado);

/** Botones de decisión. El nombre de la acción ya registrada llega en los catálogos de la API. */
export const DECISIONES = {
  enviar_evaluacion: "Enviar a evaluación crediticia",
  registrar_endoso: "Registrar endoso",
  observar_y_notificar: "Observar y notificar al cliente",
  derivar_especialista: "Derivar a especialista",
  aprobar_revision: "Aprobar tras revisión",
  confirmar_derivacion: "Confirmar derivación",
  reasignar: "Reasignar",
};

/** Acciones auditadas de una persona sobre un expediente. */
export const ACCIONES = {
  crear: "ingresó el expediente",
  revelar_dato: "consultó un dato personal",
  ver_documento: "abrió un documento original",
  corregir_campo: "corrigió un campo",
  reclasificar: "clasificó un documento",
  reintentar: "solicitó un reintento",
  decidir: "registró la decisión",
  reabrir: "reabrió el expediente",
};

const PROVEEDORES = { gemini: "Gemini", groq: "Groq" };
export const nombreProveedor = (clave) => PROVEEDORES[clave] ?? clave;

const ERRORES = {
  autenticacion: "Clave rechazada",
  permiso: "Sin permiso",
  cuota: "Límite por minuto",
  cuota_agotada: "Cuota agotada",
  servidor: "Error del servidor",
  tiempo_agotado: "Tiempo agotado",
  red: "Error de red",
  solicitud_invalida: "Solicitud inválida",
  demasiado_grande: "Demasiado grande",
  modelo_no_disponible: "Modelo no disponible",
  contenido_bloqueado: "Contenido bloqueado",
  respuesta_invalida: "Respuesta inválida",
  circuito_abierto: "Circuito abierto",
  sin_clave: "Sin clave",
  interno: "Error interno",
};
export const nombreError = (tipo) => ERRORES[tipo] ?? legible(tipo ?? "desconocido");

/** Operaciones con modelos: las del pipeline y los nodos del asistente. */
const OPERACIONES = {
  clasificacion: "Clasificación",
  extraccion: "Extracción",
  router: "Clasificación de la pregunta",
  data_agent: "Consulta de datos",
  rag_grade: "Selección de fragmentos",
  rag_rewrite: "Reformulación de la búsqueda",
  synthesize: "Redacción",
  guard_output: "Verificación",
  direct_reply: "Respuesta directa",
  evaluacion: "Evaluación",
};
export const nombreOperacion = (operacion) => OPERACIONES[operacion] ?? legible(operacion ?? "otra");

/** "saldo_deudor" como "saldo deudor". */
export const legible = (clave) => clave.replaceAll("_", " ");

export const insignia = (texto, tono = "neutra", activa = false) => html`<span class="insignia ${tono} ${activa && "activa"}">${texto}</span>`;

export function insigniaEstado(estado) {
  const { nombre, tono, activo } = ESTADOS[estado];
  return insignia(nombre, tono, activo);
}

/** Insignia con el resultado de una llamada a un modelo. */
export function resultadoDeLlamada({ resultado, tipo_error: tipo, estado_http: codigo }) {
  if (resultado === "ok") return insignia("Correcto", "ok");
  return insignia(`${nombreError(tipo)}${codigo ? ` (${codigo})` : ""}`, resultado === "omitido" ? "neutra" : "falla");
}

export const vacio = (titulo, texto = "", accion = null) =>
  html`<div class="vacio">${titulo && html`<h3>${titulo}</h3>`}${texto && html`<p>${texto}</p>`}${accion}</div>`;
