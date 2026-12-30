/** Lectura de Server-Sent Events con fetch, porque EventSource no permite enviar la cabecera Authorization. */

/** Convierte un bloque `event: ...\ndata: ...` en `{ tipo, datos }`, o null si es un comentario. */
export function leerBloque(bloque) {
  let tipo = "message";
  const datos = [];
  for (const linea of bloque.split("\n")) {
    if (linea.startsWith("event:")) tipo = linea.slice(6).trim();
    else if (linea.startsWith("data:")) datos.push(linea.slice(5).trimStart());
  }
  return datos.length ? { tipo, datos: JSON.parse(datos.join("\n")) } : null;
}

/** Recorre los eventos de un ReadableStream de bytes. */
export async function* leerEventos(flujo) {
  const lector = flujo.pipeThrough(new TextDecoderStream()).getReader();
  let pendiente = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) return;
    const bloques = (pendiente + value).split("\n\n");
    pendiente = bloques.pop();
    for (const bloque of bloques) {
      const evento = leerBloque(bloque);
      if (evento) yield evento;
    }
  }
}
