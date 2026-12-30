import assert from "node:assert/strict";
import { test } from "node:test";

import { markdown } from "../public/js/componentes/markdown.js";

const convertir = (texto) => String(markdown(texto));

test("párrafos, énfasis y citas", () => {
  assert.equal(convertir("Hay **6** expedientes [1].\n\nVer _detalle_."), '<p>Hay <strong>6</strong> expedientes <span class="cita">1</span>.</p><p>Ver <em>detalle</em>.</p>');
  assert.equal(convertir("## Resumen"), "<p><strong>Resumen</strong></p>");
  assert.equal(convertir("campo saldo_deudor_total"), "<p>campo saldo_deudor_total</p>");
});

test("listas y tablas", () => {
  assert.equal(convertir("- uno\n- dos"), "<ul><li>uno</li><li>dos</li></ul>");
  assert.equal(convertir("1. uno\n2) dos"), "<ol><li>uno</li><li>dos</li></ol>");
  assert.equal(
    convertir("| Proceso | Total |\n|---|---:|\n| Reclamo | 4 |"),
    "<table><thead><tr><th>Proceso</th><th>Total</th></tr></thead><tbody><tr><td>Reclamo</td><td>4</td></tr></tbody></table>",
  );
});

test("el HTML del modelo se muestra como texto", () => {
  assert.equal(convertir('<script>alert("x")</script>'), "<p>&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;</p>");
});
