import assert from "node:assert/strict";
import { test } from "node:test";

import { html, seguro } from "../public/js/nucleo/html.js";

test("escapa los valores interpolados", () => {
  const malicioso = `<img src=x onerror="alert('x')">`;
  assert.equal(String(html`<p title="${malicioso}">${malicioso}</p>`).includes("<img"), false);
  assert.equal(String(html`<p>${`a & "b"`}</p>`), "<p>a &amp; &quot;b&quot;</p>");
});

test("compone plantillas, arreglos y condiciones", () => {
  const filas = ["uno", "<dos>"].map((texto) => html`<li>${texto}</li>`);
  assert.equal(String(html`<ul>${filas}</ul>`), "<ul><li>uno</li><li>&lt;dos&gt;</li></ul>");
  assert.equal(String(html`${null}${undefined}${false}${true}${0}`), "0");
  assert.equal(String(html`${seguro("<br>")}`), "<br>");
});
