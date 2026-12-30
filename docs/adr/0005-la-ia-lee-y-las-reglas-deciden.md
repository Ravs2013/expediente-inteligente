# 0005. La IA lee los documentos; las reglas recomiendan y una persona decide

**Estado:** aceptada

## Contexto

Un modelo de lenguaje puede leer una boleta y también opinar si el cliente califica. Lo segundo no se puede explicar ante un reclamo,
auditar ni repetir con el mismo resultado, y en crédito al consumo la entidad debe sustentar sus decisiones.

## Decisión

Cada parte hace solo aquello en lo que es confiable:

- **El modelo lee.** Clasifica el documento y extrae sus campos. Para cada valor entrega la frase del documento que lo sustenta y su
  confianza.
- **El código verifica la lectura.** Si la evidencia no aparece en el texto del PDF, la confianza baja y el campo pasa a revisión humana.
- **Las reglas recomiendan.** El motor de `app/expedientes/reglas` es código determinista: cuadre de la boleta, dígito verificador del RUC,
  vigencias, titularidad entre documentos, capacidad de pago y plazos legales. Cada regla guarda su detalle y la norma o política que la
  respalda.
- **Una persona decide.** El analista ve la recomendación, corrige campos y cierra el expediente. Cada corrección vuelve a ejecutar las
  reglas sin llamar a ningún modelo.

El asistente sigue el mismo límite: explica el estado de un expediente, pero rechaza las preguntas que piden aprobar o negar un crédito.

## Consecuencias

- La misma lectura produce siempre la misma recomendación, y las reglas se prueban sin modelos ni red.
- Un cambio de política es un cambio de código con revisión y pruebas, no un ajuste de prompt.
- Las correcciones de los analistas miden la exactitud real de la extracción por campo y por tipo de documento.
