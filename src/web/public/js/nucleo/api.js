/** Cliente de la API. */

import { sesion } from "./sesion.js";
import { leerEventos } from "./sse.js";

export class ErrorApi extends Error {
  constructor(mensaje, estado) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado;
  }
}

/** Texto del error: `detail` es una frase, o la lista de validaciones de FastAPI. */
async function describirError(respuesta) {
  const { detail } = await respuesta.json().catch(() => ({}));
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.at(-1) ?? "dato"}: ${d.msg}`).join(". ");
  return `La solicitud falló (código ${respuesta.status}).`;
}

async function enviar(ruta, { metodo = "GET", cuerpo, formulario, signal } = {}) {
  const headers = {};
  if (sesion.token) headers.Authorization = `Bearer ${sesion.token}`;
  if (cuerpo !== undefined) headers["Content-Type"] = "application/json";
  const respuesta = await fetch(ruta, { method: metodo, headers, signal, body: formulario ?? (cuerpo === undefined ? undefined : JSON.stringify(cuerpo)) });
  if (respuesta.ok) return respuesta;
  if (respuesta.status === 401 && sesion.token) sesion.cerrar("Tu sesión venció. Vuelve a ingresar.");
  throw new ErrorApi(await describirError(respuesta), respuesta.status);
}

/** Solicitud con respuesta JSON; devuelve null si la respuesta no tiene cuerpo. */
export async function pedir(ruta, opciones) {
  const respuesta = await enviar(ruta, opciones);
  return respuesta.status === 204 ? null : respuesta.json();
}

export async function pedirArchivo(ruta, opciones) {
  return (await enviar(ruta, opciones)).blob();
}

/** Solicitud con respuesta en Server-Sent Events; recorre `{ tipo, datos }`. */
export async function* escuchar(ruta, opciones) {
  yield* leerEventos((await enviar(ruta, opciones)).body);
}

/** Ruta de un expediente o de un documento, con el identificador codificado. */
export const rutaExpediente = (id, resto = "") => `/v1/expedientes/${encodeURIComponent(id)}${resto}`;
export const rutaDocumento = (id, resto = "") => `/v1/documentos/${encodeURIComponent(id)}${resto}`;
