import assert from "node:assert/strict";
import { test } from "node:test";

import { riel, situacionDeEtapas, situacionResumida } from "../public/js/componentes/riel.js";

const CATALOGO = ["recepcion", "clasificacion", "extraccion", "validacion", "decision", "registro"].map((clave) => ({ clave, nombre: clave }));
const situaciones = (expediente, eventos) => situacionDeEtapas(CATALOGO, expediente, eventos).map(({ situacion }) => situacion);

test("la etapa en curso se adelanta con los eventos en vivo", () => {
  const expediente = { estado: "procesando", etapas: [{ etapa: "recepcion", estado: "ok", duracion_ms: 120 }] };
  assert.deepEqual(situaciones(expediente, [{ etapa: "clasificacion", estado: "en_curso" }]), ["hecho", "en-curso", "pendiente", "pendiente", "pendiente", "pendiente"]);
});

test("una etapa termina cuando empieza la siguiente, aunque su fila aún no se actualice", () => {
  const expediente = { estado: "procesando", etapas: [{ etapa: "recepcion", estado: "ok" }, { etapa: "clasificacion", estado: "en_curso" }] };
  const eventos = [
    { etapa: "clasificacion", estado: "alerta" },
    { etapa: "extraccion", estado: "en_curso" },
  ];
  assert.deepEqual(situaciones(expediente, eventos).slice(0, 3), ["hecho", "alerta", "en-curso"]);
});

test("un reintento muestra la última ejecución de cada etapa", () => {
  const etapas = [
    { etapa: "clasificacion", estado: "error", tipo_error: "servidor" },
    { etapa: "clasificacion", estado: "alerta", proveedor: "groq", respaldo: true, duracion_ms: 900 },
  ];
  const clasificacion = situacionDeEtapas(CATALOGO, { estado: "listo", etapas })[1];
  assert.equal(clasificacion.situacion, "alerta");
  assert.equal(clasificacion.tipoError, null);
  assert.match(String(riel([clasificacion])), /Respaldo: Groq/);
});

test("el error se ubica en la etapa que falló", () => {
  const etapas = [{ etapa: "extraccion", estado: "error", tipo_error: "cuota_agotada" }];
  const expediente = { estado: "error", error: { etapa: "extraccion" }, etapas };
  assert.equal(situaciones(expediente)[2], "error");
  assert.match(String(riel(situacionDeEtapas(CATALOGO, expediente))), /Cuota agotada/);
});

test("resumen de una fila de la bandeja", () => {
  const resumen = (expediente) => situacionResumida(CATALOGO, expediente).join(" ");
  assert.equal(resumen({ estado: "procesando", etapa_actual: "extraccion" }), "hecho hecho en-curso pendiente pendiente pendiente");
  assert.equal(resumen({ estado: "error", etapa_actual: "clasificacion" }), "hecho error pendiente pendiente pendiente pendiente");
  assert.equal(resumen({ estado: "observado", etapa_actual: "registro", fallas: 1 }), "hecho hecho hecho alerta hecho hecho");
});
