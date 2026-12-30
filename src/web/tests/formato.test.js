import assert from "node:assert/strict";
import { test } from "node:test";

import { cantidad, duracion, fecha, fechaHora, hora, minutosYSegundos, monto, numero, porcentaje, relativo } from "../public/js/nucleo/formato.js";

test("números, montos y porcentajes", () => {
  assert.equal(numero(1234.56, 1), "1,234.6");
  assert.equal(monto(18500), "S/ 18,500.00");
  assert.equal(porcentaje(0.875), "88 %");
  assert.equal(porcentaje(0.0123, 1), "1.2 %");
  for (const formato of [numero, monto, porcentaje, duracion]) assert.equal(formato(null), "-");
  assert.equal(cantidad(1, "documento"), "1 documento");
  assert.equal(cantidad(3, "fallo seguido", "fallos seguidos"), "3 fallos seguidos");
});

test("fechas en la hora de Lima", () => {
  const medianoche = "2026-12-29T04:59:30Z"; // 28 de diciembre, 23:59 en Lima
  assert.equal(fecha(medianoche), "28/12/2026");
  assert.equal(hora(medianoche), "23:59:30");
  assert.equal(fechaHora(medianoche), "28/12/2026 23:59");
  assert.equal(hora("2026-12-29T05:00:00Z"), "00:00:00");
  assert.equal(fecha(null), "-");
});

test("duraciones", () => {
  assert.equal(duracion(450), "450 ms");
  assert.equal(duracion(3456), "3.5 s");
  assert.equal(duracion(119_600), "2 min 0 s");
  assert.equal(duracion(3_900_000), "1 h 5 min");
  assert.equal(minutosYSegundos(75.8), "1:15");
});

test("distancia a una fecha", () => {
  const ahora = Date.parse("2026-12-29T12:00:00Z");
  assert.equal(relativo("2026-12-29T12:30:00Z", ahora), "en 30 min");
  assert.equal(relativo("2026-12-29T07:00:00Z", ahora), "hace 5 h");
  assert.equal(relativo("2027-01-01T12:00:00Z", ahora), "en 3 días");
});
