# 0004. Las fallas de los proveedores se clasifican, se reintentan y pasan al respaldo

**Estado:** aceptada

## Contexto

Los proveedores de modelos responden con límites por minuto, errores internos y tiempos de espera agotados. Tratar todos los errores igual
tiene dos costos: abandonar un expediente que se resolvía con esperar un segundo, o insistir contra un proveedor cuya clave venció. Quien
opera la plataforma necesita saber además quién respondió cada documento y por qué hubo un cambio.

## Decisión

Toda llamada a un modelo, del pipeline o del asistente, pasa por `app/modelos/resiliencia.py`:

1. **Clasificación.** Cada excepción se convierte en un `ErrorProveedor` con uno de quince tipos, a partir del estado HTTP, la excepción y
   el cuerpo de la respuesta.
2. **Reintento.** Los errores pasajeros se repiten con el mismo proveedor hasta tres intentos, con espera exponencial y variación aleatoria.
   Se respeta la espera que indica el proveedor si no supera el máximo.
3. **Respaldo.** Después del tercer intento, o de inmediato ante un error que no se resuelve repitiendo, responde el siguiente proveedor.
4. **Circuito.** Cinco fallas seguidas, o una clave inválida, ponen al proveedor en pausa. Durante la pausa las llamadas van directo al
   respaldo; al terminar, una llamada de prueba decide si se reanuda.
5. **Registro.** Cada intento queda en `obs.llamadas_modelo` con su resultado, duración, tokens y el expediente o la pregunta de origen. Lo
   muestran la web app y el reporte de Power BI.

Los reintentos propios de los SDK están desactivados: la política es una sola y se puede medir.

## Consecuencias

- Un proveedor caído no detiene la operación mientras el otro responda, y el usuario ve la causa del cambio en la línea de tiempo.
- El circuito vive en la memoria de cada réplica. Una réplica nueva puede repetir las primeras fallas antes de abrir el suyo; se prefirió
  eso a depender de un almacén compartido para llamar a un modelo.
- Los errores que se deben al contenido (documento demasiado grande, contenido bloqueado) no cuentan contra el proveedor.
