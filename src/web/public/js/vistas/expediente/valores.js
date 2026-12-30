/** Lectura y escritura de los valores extraídos, según el tipo de cada campo. */

import { monto, numero } from "../../nucleo/formato.js";

const NUMERICOS = ["monto", "porcentaje"];
const SEPARADOR = "; ";

/** Texto de un valor, o null si el campo no se encontró. */
export function mostrarValor(valor, tipo) {
  if (valor === null || valor === undefined || valor === "") return null;
  if (typeof valor === "boolean") return valor ? "Sí" : "No";
  if (Array.isArray(valor)) return valor.map((item) => (typeof item === "object" ? describirMovimiento(item) : item)).join(SEPARADOR);
  if (typeof valor === "number") return tipo === "monto" ? monto(valor) : numero(valor, 2);
  return String(valor);
}

const describirMovimiento = ({ fecha, comercio, importe }) => [fecha, comercio, importe != null && monto(importe)].filter(Boolean).join(" ");

/** Los movimientos no se editan campo a campo: se corrige el monto reclamado. */
export const esEditable = (tipo) => tipo !== "movimientos";

/** Texto inicial del editor. */
export const textoEditable = (valor) => (Array.isArray(valor) ? valor.join(SEPARADOR) : String(valor ?? ""));

/** Convierte lo que se escribió en el editor al tipo del campo. Lanza un error si no es válido. */
export function leerValor(texto, tipo) {
  const limpio = texto.trim();
  if (!limpio) throw new Error("Escribe el valor correcto.");
  if (tipo === "booleano") return limpio === "true";
  if (tipo === "lista") return limpio.split(";").map((item) => item.trim()).filter(Boolean);
  if (!NUMERICOS.includes(tipo)) return limpio;
  const valor = Number(limpio);
  if (Number.isNaN(valor)) throw new Error("Escribe un número, por ejemplo 4450.10.");
  return valor;
}
