import assert from "node:assert/strict";
import { test } from "node:test";

import { crearRuta, leerRuta } from "../public/js/nucleo/rutas.js";

test("lee la vista, el argumento y los parámetros", () => {
  const { vista, argumento, parametros } = leerRuta("#/expediente/EXP-2026-000001?q=ana%20torres");
  assert.deepEqual([vista, argumento, parametros.get("q")], ["expediente", "EXP-2026-000001", "ana torres"]);
  assert.equal(leerRuta("").vista, "");
});

test("crea rutas sin parámetros vacíos", () => {
  assert.equal(crearRuta("bandeja", "", { grupo: "listos", proceso: "", q: null }), "#/bandeja?grupo=listos");
  assert.equal(crearRuta("expediente", "a/b"), "#/expediente/a%2Fb");
});
