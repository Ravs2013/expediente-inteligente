import assert from "node:assert/strict";
import { test } from "node:test";

import { leerBloque, leerEventos } from "../public/js/nucleo/sse.js";

test("lee eventos partidos en varios trozos e ignora los comentarios", async () => {
  const texto = 'event: evento\ndata: {"mensaje":"Extracción"}\n\n: activo\n\nevent: fin\ndata: {}\n\n';
  const bytes = new TextEncoder().encode(texto);
  const flujo = ReadableStream.from([bytes.slice(0, 41), bytes.slice(41, 42), bytes.slice(42)]); // corta la "ó" a la mitad
  assert.deepEqual(await Array.fromAsync(leerEventos(flujo)), [
    { tipo: "evento", datos: { mensaje: "Extracción" } },
    { tipo: "fin", datos: {} },
  ]);
});

test("un comentario no es un evento", () => {
  assert.equal(leerBloque(": activo"), null);
});
