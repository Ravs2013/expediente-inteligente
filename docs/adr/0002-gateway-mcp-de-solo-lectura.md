# 0002. El asistente consulta los datos por un gateway MCP de solo lectura

**Estado:** aceptada

## Contexto

El asistente responde con cifras y listas exactas, pero los expedientes contienen datos personales y el modelo de lenguaje no es una
frontera de seguridad: una instrucción oculta en una pregunta o en un documento puede pedirle cualquier cosa.

Las preguntas son de dos clases. «¿Cuántas compras de deuda están observadas?» necesita una consulta exacta. «¿Qué documentos presenta un
trabajador independiente?» necesita contenido de las políticas. La búsqueda semántica recupera una muestra de fragmentos: sirve para lo
segundo, no para contar.

## Decisión

- **Datos vivos**: ocho herramientas de solo lectura que publica un gateway propio con el protocolo MCP.
- **Políticas y normativa**: recuperación híbrida en Azure AI Search, sobre documentos que no contienen datos de clientes.
- Las preguntas mixtas usan ambas fuentes en paralelo y la respuesta cita cada una.

El gateway es un servicio aparte, con su propia identidad, y aplica controles que no dependen del modelo:

- se conecta con un rol de PostgreSQL que solo puede leer las vistas `mcp`: no tienen DNI, cuentas ni contactos, y del cliente muestran las
  iniciales;
- autoriza cada herramienta según el rol de la persona, que la API envía en cabeceras y nunca pasa por el modelo;
- limpia los textos libres, recorta las respuestas grandes y registra cada llamada con un seudónimo;
- solo es accesible dentro del ambiente de Container Apps y con una clave de servicio.

## Alternativas

- **SQL generado por el modelo**: cubre cualquier pregunta, pero deja la seguridad y la exactitud en manos del modelo.
- **Herramientas dentro de la API**: evita un salto de red, pero la API tiene permisos de escritura y acceso a los datos personales.

## Consecuencias

- Una inyección que convenza al modelo no puede escribir, ni leer lo que el rol no permite.
- Una pregunta de datos nueva puede necesitar una herramienta nueva, con su vista, su permiso y su prueba.
- El gateway usa una versión del SDK de MCP distinta de la que admite el cliente de LangChain. Al ser imágenes separadas, no se afectan.
