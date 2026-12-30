/** Rutas con hash: `#/vista/argumento?parametro=valor`. */

export function leerRuta(hash) {
  const [camino, consulta = ""] = hash.replace(/^#\/?/, "").split("?");
  const [vista = "", argumento = ""] = camino.split("/");
  return { vista, argumento: decodeURIComponent(argumento), parametros: new URLSearchParams(consulta) };
}

export function crearRuta(vista, argumento = "", parametros = {}) {
  const consulta = new URLSearchParams(Object.entries(parametros).filter(([, valor]) => valor));
  return `#/${vista}${argumento && `/${encodeURIComponent(argumento)}`}${consulta.size ? `?${consulta}` : ""}`;
}

export function ir(vista, argumento, parametros) {
  location.hash = crearRuta(vista, argumento, parametros);
}

/** Actualiza los parámetros de la URL sin volver a montar la vista. */
export function fijarParametros(vista, parametros) {
  history.replaceState(null, "", crearRuta(vista, "", parametros));
}
