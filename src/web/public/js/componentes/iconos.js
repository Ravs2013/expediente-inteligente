/** Íconos SVG de trazo, en dos tamaños de lienzo: 24 para la navegación y 16 para los controles. */

import { seguro } from "../nucleo/html.js";

const trazo = (lado, grosor, contenido) =>
  seguro(`<svg viewBox="0 0 ${lado} ${lado}" fill="none" stroke="currentColor" stroke-width="${grosor}" aria-hidden="true">${contenido}</svg>`);
const grande = (contenido) => trazo(24, 1.7, contenido);
const chico = (contenido, grosor = 1.6) => trazo(16, grosor, contenido);

export const ICONOS = {
  bandeja: grande('<path d="M4 13l2.5-7h11L20 13v6H4z"/><path d="M4 13h5l1 2h4l1-2h5"/>'),
  nuevo: grande('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M12 10v7M8.5 13.5h7"/>'),
  asistente: grande('<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9.5h8M8 12.5h5"/>'),
  indicadores: grande('<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>'),
  plataforma: grande('<circle cx="7" cy="12" r="3"/><circle cx="17" cy="7" r="3"/><circle cx="17" cy="17" r="3"/><path d="M9.7 10.7l4.6-2.4M9.7 13.3l4.6 2.4"/>'),
  cuentas: grande('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.1-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 5.2a3.2 3.2 0 0 1 0 6M18 15c2 .7 3.2 2.3 3.5 5"/>'),
  documento: grande('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h4"/>'),
  subir: grande('<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>'),
  buscar: trazo(24, 2, '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'),
  ok: chico('<path d="M3.5 8.5l3 3 6-7"/>', 2.6),
  alerta: chico('<path d="M8 3v6M8 11.8v1.7"/>', 2.6),
  falla: chico('<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>', 2.6),
  na: chico('<path d="M4 8h8"/>', 2.4),
  ver: chico('<path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>'),
  reintentar: chico('<path d="M2.8 8a5.2 5.2 0 1 0 1.6-3.8"/><path d="M2.5 2.5v3h3"/>', 1.8),
  copiar: chico('<rect x="5" y="5" width="8.5" height="8.5" rx="1.5"/><path d="M3 10.5V3.5a1 1 0 0 1 1-1h6.5"/>'),
  salir: chico('<path d="M6 2.5H3.5v11H6M10 5l3 3-3 3M13 8H6"/>'),
};

export const LOGO = seguro(
  '<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#fff"/><path d="M10 7.5h9l4 4v13H10z" fill="none" stroke="#002a8d" stroke-width="2"/><path d="M19 7.5v4h4" fill="none" stroke="#002a8d" stroke-width="2"/><circle cx="16.5" cy="18" r="2.6" fill="#ff7800"/></svg>',
);
