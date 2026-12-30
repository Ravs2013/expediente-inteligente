/**
 * Sesión del usuario. El token se guarda en sessionStorage: dura lo que la pestaña y viaja solo en la cabecera
 * Authorization, nunca en la URL ni en una cookie.
 */

const CLAVE = "sesion";

function leer() {
  try {
    return JSON.parse(sessionStorage.getItem(CLAVE));
  } catch {
    return null;
  }
}

let actual = leer();

export const sesion = {
  get token() {
    return actual?.token ?? null;
  },

  get usuario() {
    return actual?.usuario ?? null;
  },

  /** Guarda la respuesta de `POST /v1/sesion` o de `POST /v1/sesion/clave`. */
  iniciar({ token, usuario }) {
    actual = { token, usuario };
    sessionStorage.setItem(CLAVE, JSON.stringify(actual));
  },

  /** Borra los datos de la pestaña y recarga la aplicación en el inicio de sesión. */
  cerrar(motivo = "") {
    sessionStorage.clear();
    if (motivo) sessionStorage.setItem("motivo-cierre", motivo);
    location.hash = "#/acceso";
    location.reload();
  },

  /** Motivo por el que se cerró la última sesión; se lee una sola vez. */
  motivoDeCierre() {
    const motivo = sessionStorage.getItem("motivo-cierre");
    sessionStorage.removeItem("motivo-cierre");
    return motivo;
  },
};
