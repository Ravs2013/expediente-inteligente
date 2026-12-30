import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    files: ["public/**/*.js"],
    languageOptions: { globals: globals.browser },
    rules: {
      "no-restricted-properties": ["error", { property: "innerHTML", message: "Usa pintar() de nucleo/dom.js: solo acepta plantillas con escape." }],
      "no-restricted-syntax": ["error", { selector: "Literal[value=/style=/]", message: "La CSP bloquea los estilos en línea: usa una clase." }],
    },
  },
  { files: ["public/js/nucleo/dom.js"], rules: { "no-restricted-properties": "off" } },
  { files: ["tests/**/*.js", "*.config.js"], languageOptions: { globals: globals.node } },
  {
    rules: {
      eqeqeq: ["error", "always", { null: "ignore" }],
      "no-shadow": "error",
      "no-var": "error",
      "object-shorthand": "error",
      "prefer-const": "error",
      "prefer-template": "error",
    },
  },
];
