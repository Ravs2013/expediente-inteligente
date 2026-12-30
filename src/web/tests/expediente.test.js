import assert from "node:assert/strict";
import { test } from "node:test";

import { Cronometro } from "../public/js/nucleo/cronometro.js";
import { resumir } from "../public/js/vistas/indicadores.js";
import { leerValor, mostrarValor, textoEditable } from "../public/js/vistas/expediente/valores.js";

test("muestra cada tipo de valor", () => {
  assert.equal(mostrarValor(4450.1, "monto"), "S/ 4,450.10");
  assert.equal(mostrarValor(89.9, "porcentaje"), "89.90");
  assert.equal(mostrarValor(false, "booleano"), "No");
  assert.equal(mostrarValor(["Muerte natural", "Invalidez"], "lista"), "Muerte natural; Invalidez");
  assert.equal(mostrarValor([{ fecha: "02/12/2026", comercio: "TIENDA", importe: 389 }], "movimientos"), "02/12/2026 TIENDA S/ 389.00");
  assert.equal(mostrarValor(null, "texto"), null);
});

test("convierte lo escrito al tipo del campo", () => {
  assert.equal(leerValor(" 4450.10 ", "monto"), 4450.1);
  assert.equal(leerValor("true", "booleano"), true);
  assert.deepEqual(leerValor(textoEditable(["a", "b"]), "lista"), ["a", "b"]);
  assert.throws(() => leerValor("cuatro mil", "monto"), /número/);
  assert.throws(() => leerValor("  ", "texto"), /Escribe/);
});

test("el cronómetro no cuenta el tiempo en pausa", () => {
  let ahora = 0;
  const cronometro = new Cronometro(() => ahora);
  ahora = 5000;
  cronometro.pausar();
  ahora = 60_000;
  assert.equal(cronometro.segundos, 5);
  cronometro.reanudar();
  ahora = 62_000;
  assert.equal(cronometro.segundos, 7);
});

test("cada indicador se pondera por los expedientes sobre los que se calculó", () => {
  const procesos = [
    { expedientes: 3, procesados: 3, cerrados: 2, directo: 1, sla: 1, minutos_referencia: 35, minutos_revision: 5 },
    { expedientes: 1, procesados: 1, cerrados: 0, directo: 0, sla: 0, minutos_referencia: 50, minutos_revision: null },
    { expedientes: 0, procesados: 0, cerrados: 0, directo: null, sla: null, minutos_referencia: 45, minutos_revision: null },
  ];
  assert.deepEqual(resumir(procesos), { expedientes: 4, cerrados: 2, directo: 0.75, sla: 0.75, horasLiberadas: 1 });
});
