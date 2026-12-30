# Arquitectura

## Componentes

| Componente | Código | En Azure | Responsabilidad |
|---|---|---|---|
| API | `src/backend` | Container App con ingreso público | Web app, sesiones, recepción de expedientes, línea de tiempo en vivo y asistente IA |
| Procesador | `src/backend` | Container App sin ingreso, escalado por el largo de la cola | Clasificación, extracción, reglas, recomendación y registro |
| Gateway MCP | `src/gateway` | Container App con ingreso interno | Herramientas de solo lectura del asistente sobre los datos |
| Ingesta | `src/ingesta` | Job diario | Sincroniza la base de conocimiento con el índice de búsqueda |
| Evaluación y retención | `src/backend` | Jobs programados | Califican una muestra de las respuestas y eliminan las conversaciones antiguas |
| Web app | `src/web` | La sirve la API | Bandeja, expediente, asistente, indicadores, plataforma y cuentas |

La API, el procesador y las tareas usan la misma imagen con comandos distintos. El diagrama general está en el
[README](../README.md#arquitectura).

## Recorrido de un expediente

```mermaid
sequenceDiagram
    actor Analista
    participant API
    participant Blob as Blob Storage
    participant Cola as Storage Queue
    participant Procesador
    participant IA as Gemini o Groq
    participant BD as PostgreSQL

    Analista->>API: PDF y datos de la solicitud
    API->>API: Inspecciona cada PDF
    API->>Blob: Guarda los originales
    API->>BD: Crea el expediente
    API->>Cola: Encola su número
    API-->>Analista: Número de expediente
    Analista->>API: Abre la línea de tiempo (SSE)
    Cola-->>Procesador: Entrega el mensaje
    Procesador->>Blob: Lee los PDF
    loop Cada documento
        Procesador->>IA: Clasifica y extrae los campos con su evidencia
        Procesador->>Procesador: Busca la evidencia en el texto del PDF
        Procesador->>BD: Guarda campos y eventos
    end
    Procesador->>Procesador: Evalúa las reglas
    Procesador->>BD: Guarda reglas y recomendación
    Procesador->>Cola: Elimina el mensaje
    API-->>Analista: Eventos de cada etapa, en vivo
    Analista->>API: Corrige campos si hace falta y decide
```

La recepción admite hasta 8 documentos de 15 MB. Un PDF vacío, protegido, dañado, repetido o de más de 40 páginas queda marcado como no
procesable, sin detener a los demás. Si Blob Storage o la cola no responden, el ingreso se rechaza completo: no queda un expediente
detenido.

```mermaid
stateDiagram-v2
    state "En cola" as recibido
    state "Procesando" as procesando
    state "Con recomendación" as recomendado {
        state "Listo para evaluación" as listo
        state "Observado al cliente" as observado
        state "En revisión" as en_revision
        state "Derivado" as derivado
    }
    state "Con error" as error
    state "Cerrado" as cerrado

    [*] --> recibido
    recibido --> procesando
    procesando --> recomendado
    procesando --> recibido: error pasajero
    procesando --> error: error definitivo
    error --> recibido: reintentar
    recomendado --> recibido: clasificación manual
    recomendado --> cerrado: decisión del analista
    cerrado --> recomendado: reabrir
```

La corrección de un campo vuelve a evaluar las reglas al momento, sin pasar por la cola ni llamar a un modelo. Las decisiones de diseño
están en [0001](adr/0001-pipeline-asincrono-con-cola.md) y [0005](adr/0005-la-ia-lee-y-las-reglas-deciden.md).

## Llamadas a los modelos

```mermaid
flowchart LR
    llamada([Llamada]) --> circuito{¿El proveedor<br/>está en pausa?}
    circuito -- no --> intento[Intento]
    circuito -- sí --> respaldo[Siguiente proveedor]
    intento -- responde --> fin([Resultado])
    intento -- error pasajero --> quedan{¿Quedan<br/>intentos?}
    quedan -- sí, tras una espera --> intento
    quedan -- no --> respaldo
    intento -- error definitivo --> respaldo
    respaldo -- responde --> fin
    respaldo -- también falla --> aviso([Error con su causa<br/>y una sugerencia])
```

Cada intento se guarda en `obs.llamadas_modelo`. Los tipos de error, las esperas y las reglas del circuito están en
[0004](adr/0004-resiliencia-de-proveedores.md).

## Asistente

El grafo de LangGraph se define en `src/backend/app/asistente/graph/builder.py`:

```mermaid
flowchart TD
    pregunta([Pregunta]) --> guard_input
    guard_input --> router
    guard_input -- ataque o texto inválido --> refuse
    router -- decisión crediticia o dato sensible --> refuse
    router -- falta un dato --> clarify
    router -- saludo o fuera de alcance --> direct_reply
    router -- expedientes, indicadores, mixto --> data_agent
    router -- normativa, mixto --> rag_retrieve

    subgraph rag [rag]
        rag_retrieve --> rag_grade
        rag_grade -- nada útil, una vez --> rag_rewrite
        rag_rewrite --> rag_retrieve
    end

    data_agent --> synthesize
    rag_grade --> synthesize
    synthesize --> guard_output
    guard_output -- sin fundamento, una vez --> synthesize
    guard_output --> finalize

    refuse & clarify & direct_reply & finalize --> respuesta([Respuesta])
```

| Nodo | Qué hace |
|---|---|
| `guard_input` | Límite de longitud, detector local en español y Llama Prompt Guard 2 |
| `router` | Detecta la intención y las entidades, y reescribe la pregunta para que se entienda sin el historial |
| `data_agent` | Consulta las herramientas del gateway MCP, con un máximo de llamadas por pregunta |
| `rag` | Búsqueda híbrida filtrada por rol, descarte de fragmentos con instrucciones ocultas y calificación de su utilidad |
| `synthesize` | Redacta solo con las fuentes reunidas y cita cada una con su número |
| `guard_output` | Verifica con otro modelo que la respuesta esté respaldada, y elimina datos personales, HTML y enlaces externos |

Si el gateway no está disponible, el asistente lo dice y responde con la base de conocimiento cuando la pregunta lo permite. La conversación
se conserva en PostgreSQL y pertenece a quien la inició.

## Datos

Una base de PostgreSQL con un esquema por responsabilidad:

| Esquema | Contenido | Quién accede |
|---|---|---|
| `acceso` | Cuentas y hash de contraseñas | API |
| `exp` | Expedientes, documentos, campos, reglas, eventos, etapas y auditoría | API y procesador |
| `asistente` | Conversaciones, preguntas y valoraciones, con los datos personales enmascarados | API y tareas |
| `obs` | Intentos de llamada a los modelos | API, procesador y tareas |
| `mcp` | Vistas minimizadas: sin DNI, cuentas ni contactos | Gateway, solo lectura |
| `bi` | Vistas para el análisis, sin datos que identifiquen a los clientes | Lectores de Power BI, solo lectura |

El esquema se versiona en `src/backend/app/db/sql`: los archivos `V<N>__` se aplican una sola vez y los `R__` cada vez que cambian. Lo hace
la API al arrancar, con un bloqueo que impide que dos réplicas migren a la vez.

Los PDF están en Blob Storage y solo se entregan a través de la API, que registra quién abrió cada documento.

## Seguridad

- **Personas**: roles de analista, supervisor y auditor. Los datos personales se muestran enmascarados; ver uno queda en la auditoría.
- **Servicios**: una identidad administrada por componente, con permisos sobre cada secreto, contenedor o cola
  ([`permisos.bicep`](../infra/modulos/permisos.bicep)). No hay contraseñas de base de datos ni claves de almacenamiento.
- **Modelos**: ningún control de acceso depende de ellos. El gateway autoriza cada herramienta por el rol de la persona y no puede escribir.
- **Navegador**: política de seguridad de contenido sin scripts ni estilos en línea, y sin recursos de otros dominios.
- **Registros**: guardan un seudónimo en lugar del usuario, y no incluyen el contenido de las preguntas ni de los documentos.

## Observabilidad

- **Application Insights**: trazas de punta a punta, registros JSON con el identificador de la solicitud y métricas del asistente. Las
  consultas y las alertas están en [`observability`](../observability), y el tablero técnico se despliega con la plataforma.
- **Power BI**: indicadores de los procesos, la extracción, los proveedores y el asistente ([detalle](../analytics/powerbi/README.md)).
- **Web app**: la vista *Plataforma* muestra el estado de cada componente y de los circuitos.

## Decisiones

| Decisión | Resumen |
|---|---|
| [0001](adr/0001-pipeline-asincrono-con-cola.md) | El pipeline procesa los expedientes de forma asíncrona, con una cola |
| [0002](adr/0002-gateway-mcp-de-solo-lectura.md) | El asistente consulta los datos por un gateway MCP de solo lectura |
| [0003](adr/0003-proveedores-de-modelos-externos.md) | Los modelos son de proveedores externos y se eligen por configuración |
| [0004](adr/0004-resiliencia-de-proveedores.md) | Las fallas de los proveedores se clasifican, se reintentan y pasan al respaldo |
| [0005](adr/0005-la-ia-lee-y-las-reglas-deciden.md) | La IA lee los documentos; las reglas recomiendan y una persona decide |
| [0006](adr/0006-identidades-administradas-y-minimo-privilegio.md) | Cada componente tiene su propia identidad, con los permisos mínimos |
| [0007](adr/0007-cuentas-propias-con-sesiones-firmadas.md) | Las cuentas de la web app viven en PostgreSQL, con sesiones firmadas |
| [0008](adr/0008-prompts-versionados-y-salidas-validadas.md) | Los prompts se versionan y las respuestas estructuradas se validan |
| [0009](adr/0009-plataforma-y-servicios-por-separado.md) | La plataforma y cada servicio se despliegan por separado |
| [0010](adr/0010-web-app-sin-compilacion.md) | La web app son módulos del navegador, sin framework ni compilación |
| [0011](adr/0011-analitica-sobre-vistas-de-postgresql.md) | Power BI lee vistas de PostgreSQL preparadas para el análisis |
