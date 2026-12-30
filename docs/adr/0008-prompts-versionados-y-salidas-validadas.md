# 0008. Los prompts se versionan y las respuestas estructuradas se validan

**Estado:** aceptada

## Contexto

Un prompt cambia el comportamiento del sistema tanto como el código, pero escrito como texto suelto no se puede comparar con el anterior ni
saber cuál produjo una respuesta. Además, un modelo puede devolver un JSON con la forma correcta y el contenido incoherente: citar un
fragmento que no recibió o pedir una aclaración sin escribir la pregunta.

## Decisión

- **Catálogo de prompts.** Cada prompt es un archivo `plantillas/<nombre>/v<N>.yaml` con instrucciones, variables declaradas y una sola
  versión activa. El catálogo completo se valida al arrancar y se renderiza en un entorno aislado, donde una variable faltante es un error.
- **Trazabilidad.** Cada pregunta guarda qué versión de cada prompt la respondió. `PROMPT_VERSIONES` activa una versión candidata en un
  ambiente, y `evals` la compara con la vigente.
- **Salidas validadas.** El proveedor recibe un esquema reducido, sin las palabras clave que algunos rechazan. La respuesta se valida en
  local con el modelo Pydantic completo y el contexto de la pregunta. Si no cumple, el modelo recibe los errores y la corrige una vez; si no
  lo logra, responde el proveedor de respaldo.
- **Evaluación.** `evals/umbrales.yaml` define la calidad mínima para publicar un cambio, y una tarea califica en producción una muestra de
  las respuestas.

## Consecuencias

- Cambiar un prompt es crear una versión, medirla y activarla, con su historial en git.
- Una corrección agrega una llamada al modelo. Se limita a una para acotar la latencia y la cuota.
