# 0010. La web app son módulos del navegador, sin framework ni compilación

**Estado:** aceptada

## Contexto

La web app tiene nueve vistas para usuarios internos. Un framework con su empaquetador suma cientos de dependencias que hay que actualizar y
auditar, y un paso de compilación entre el código y lo que se ejecuta.

## Decisión

HTML, CSS y módulos de JavaScript estándar, servidos por la API tal como están en el repositorio:

- un núcleo pequeño (`js/nucleo`) para rutas, sesión, llamadas a la API, eventos en vivo y formato;
- componentes y vistas que devuelven plantillas. La función `html` escapa todos los valores y ESLint prohíbe asignar `innerHTML` por otro
  camino;
- una política de seguridad de contenido sin excepciones: ni scripts ni estilos en línea, ni recursos de otros dominios. Las tipografías
  están en el repositorio.

## Consecuencias

- No hay dependencias en producción: npm solo instala ESLint para el desarrollo.
- El mismo origen sirve la web app y la API, así que no hace falta CORS ni un segundo despliegue.
- Si la interfaz creciera en vistas o en equipo, un framework con componentes tipados pasaría a ser la mejor opción.
