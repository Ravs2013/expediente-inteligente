/** Avisos breves en la esquina de la pantalla. */

const DURACION_MS = { info: 4200, error: 7000 };

export function avisar(texto, tipo = "info") {
  const aviso = document.createElement("div");
  aviso.className = `aviso ${tipo}`;
  aviso.textContent = texto;
  document.getElementById("avisos").append(aviso);
  setTimeout(() => aviso.remove(), DURACION_MS[tipo]);
}

/** Muestra un error, salvo que se deba a que la vista se cerró. */
export function avisarError(error) {
  if (error.name === "AbortError") return;
  console.error(error);
  avisar(error.message, "error");
}
