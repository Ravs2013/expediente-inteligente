# 0003. Los modelos son de proveedores externos y se eligen por configuración

**Estado:** aceptada

## Contexto

La plataforma necesita leer PDF completos, incluso escaneados, redactar con herramientas y clasificar rápido. No todas las suscripciones de
Azure permiten crear recursos de Microsoft Foundry o Azure OpenAI, y depender de un solo proveedor deja a la operación sin alternativa
cuando este falla o agota su cuota.

## Decisión

Se usan dos proveedores por API: Gemini y Groq. Cada función tiene un modelo principal y uno de respaldo, escritos como `proveedor:modelo`
en variables de entorno.

| Función | Principal | Respaldo |
|---|---|---|
| Lectura de documentos | `gemini:gemini-3.5-flash-lite`, con el PDF completo | `groq:openai/gpt-oss-120b`, con el texto del PDF |
| Agente de datos y redacción | `gemini:gemini-3.5-flash-lite` | `groq:openai/gpt-oss-120b` |
| Router, calificación y juez | `groq:openai/gpt-oss-20b` | `gemini:gemini-3.5-flash-lite` |
| Vectores de la base de conocimiento | `gemini:gemini-embedding-2` | Búsqueda por palabras y semantic ranker |
| Detección de inyección | `groq:meta-llama/llama-prompt-guard-2-86m` | Detector local en español |

La redacción y el juez tienen modelos principales distintos, para que ninguno califique su propia respuesta.

Las claves viven en Key Vault y cada servicio lee solo las que usa. Con una sola clave la plataforma funciona sin respaldo.

## Alternativas

- **Azure OpenAI**: mantiene los datos dentro de Azure y evita las claves. Es la opción a evaluar si la suscripción lo permite: exige
  agregar el proveedor en `app/modelos` y su cliente de lectura en `app/expedientes/extraccion`.
- **Modelos propios en GPU**: control total, con un costo fijo que este volumen no justifica.

## Consecuencias

- **Privacidad**: el contenido de los documentos sale de Azure hacia el proveedor. Antes de usar datos de clientes hacen falta un plan de
  pago que excluya su uso para entrenamiento, un acuerdo de tratamiento y la evaluación del flujo transfronterizo de datos personales.
- Los niveles gratuitos limitan las solicitudes por minuto y por día. La [decisión 0004](0004-resiliencia-de-proveedores.md) define cómo se
  absorben esos límites.
- El respaldo de lectura necesita que el PDF tenga texto. Para los escaneos se puede configurar un modelo de visión en
  `MODELO_VISION_RESPALDO`; sin él, un escaneo depende del proveedor principal y, si no se recupera, queda en error para reintentarlo.
