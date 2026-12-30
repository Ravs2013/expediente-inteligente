# 0001. El pipeline procesa los expedientes de forma asíncrona, con una cola

**Estado:** aceptada

## Contexto

Leer los documentos de un expediente con modelos de IA toma de segundos a minutos, según las páginas, los reintentos y el proveedor que
responda. Hacerlo dentro de la solicitud HTTP dejaría al usuario esperando, perdería el trabajo si la réplica se reinicia y obligaría a
escalar la API al ritmo de los documentos.

## Decisión

La API recibe los PDF, los valida, los guarda en Blob Storage y encola el número de expediente en Storage Queues. Un proceso aparte, el
procesador, consume la cola y ejecuta clasificación, extracción, validación, decisión y registro.

- Mientras se procesa, el mensaje queda oculto. Si el procesador muere, reaparece y otra réplica continúa.
- Un error pasajero devuelve el mensaje a la cola con espera creciente (20, 60 y 180 segundos). Un error definitivo, o la tercera entrega
  fallida, deja el expediente en `error` con su causa y mueve el mensaje a la cola de no procesados.
- Cada etapa omite los documentos que ya terminó, así que un reintento no repite lecturas pagadas.
- KEDA escala el procesador según el largo de la cola, de cero a varias réplicas.
- La web app sigue el avance en vivo con Server-Sent Events, a partir de los eventos que cada etapa guarda en PostgreSQL.

## Alternativas

- **Service Bus**: ofrece sesiones, orden y cola de mensajes fallidos propia, que este flujo no necesita: el estado vive en PostgreSQL y el
  mensaje solo lleva un identificador. Storage Queues cuesta menos y comparte la cuenta de los documentos.
- **Durable Functions**: resuelve la orquestación, pero agrega otro modelo de programación y de despliegue para cinco pasos en secuencia.

## Consecuencias

- El primer expediente después de una pausa espera a que arranque el contenedor. `REPLICAS_MINIMAS=1` lo evita a cambio de un costo fijo.
- El procesamiento es *al menos una vez*: cada escritura del pipeline debe poder repetirse sin duplicar datos.
