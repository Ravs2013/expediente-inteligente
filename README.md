# Expediente Inteligente

[![Calidad y publicación](../../actions/workflows/azure-dev.yml/badge.svg)](../../actions/workflows/azure-dev.yml)

Plataforma para el back office de Banca de Consumo. Recibe los PDF de un expediente, los clasifica, extrae sus datos con la evidencia de
cada uno, valida las reglas del proceso y recomienda el siguiente paso. El analista atiende las excepciones y toma la decisión.

![Expediente con una boleta que no cuadra](docs/imagenes/expediente.png)

*La IA leyó los montos de la boleta y una regla detectó que no cuadran. Todas las imágenes usan datos sintéticos.*

## Qué hace

- **Lee los documentos completos**, con texto o escaneados: boletas de pago, recibos por honorarios, constancias de deuda, pólizas y
  reclamos. Cada valor guarda la frase que lo sustenta. Si el PDF tiene texto, el código comprueba que esa frase exista.
- **Recomienda con reglas, no con IA**: cuadre de la boleta, dígito verificador del RUC, vigencias, titularidad entre documentos, capacidad
  de pago y plazo legal de los reclamos. Cada regla muestra su detalle y la norma o política que la respalda.
- **Muestra el avance en vivo**: qué etapa corre, cuánto tardó, qué proveedor respondió y la causa de cada error.
- **Responde preguntas con sus fuentes**: un asistente consulta los expedientes con herramientas de solo lectura y las políticas con
  búsqueda semántica, cita cada dato y verifica la respuesta antes de mostrarla.
- **Sigue operando si un proveedor de IA falla**: tres intentos y luego el respaldo, con un circuito que evita insistir contra un servicio
  caído.
- **Mide la operación** en Power BI: procesamiento directo, plazos, exactitud por campo, proveedores y uso del asistente.

| Bandeja | Asistente |
|---|---|
| ![Bandeja de expedientes con su estado y recomendación](docs/imagenes/bandeja.png) | ![Asistente con una respuesta que cita su fuente](docs/imagenes/asistente.png) |

## Arquitectura

```mermaid
flowchart LR
    personas([Analistas, supervisores<br/>y auditores])
    modelos{{Gemini y Groq}}
    bi([Power BI])

    subgraph aca [Azure Container Apps]
        api[API<br/>web app y asistente]
        procesador[Procesador<br/>de expedientes]
        gateway[Gateway MCP<br/>solo lectura]
        tareas[Tareas programadas]
    end

    subgraph datos [Datos]
        storage[(Blob Storage<br/>y Storage Queue)]
        bd[(PostgreSQL)]
        busqueda[(AI Search)]
    end

    personas -- HTTPS y SSE --> api
    api -- PDF y mensajes --> storage
    storage -- cola que escala con KEDA --> procesador
    procesador -- clasifica y extrae --> modelos
    api -- redacta --> modelos
    procesador --> bd
    api --> bd
    api -- herramientas --> gateway
    gateway --> bd
    api -- políticas --> busqueda
    tareas --> bd & busqueda
    bd -- vistas --> bi
```

Key Vault guarda los secretos y Application Insights reúne trazas, registros y métricas. Las decisiones que dan forma al sistema:

- El modelo de lenguaje **no decide ni es una frontera de seguridad**. Solo lee y redacta; las reglas son código y el gateway autoriza cada
  consulta por el rol de la persona ([0002](docs/adr/0002-gateway-mcp-de-solo-lectura.md),
  [0005](docs/adr/0005-la-ia-lee-y-las-reglas-deciden.md)).
- El procesamiento es **asíncrono y repetible**: un reinicio o un error pasajero no pierde un expediente
  ([0001](docs/adr/0001-pipeline-asincrono-con-cola.md)).
- **Una identidad por componente**, con permisos sobre cada secreto, contenedor o cola. No hay contraseñas de base de datos ni claves de
  almacenamiento ([0006](docs/adr/0006-identidades-administradas-y-minimo-privilegio.md)).
- **Toda la infraestructura es código**: no hay recursos creados a mano ni scripts de despliegue
  ([0009](docs/adr/0009-plataforma-y-servicios-por-separado.md)).

El detalle está en [arquitectura](docs/arquitectura.md).

## Tecnologías

| Área | Herramientas |
|---|---|
| Servicios | Python 3.12, FastAPI, LangGraph, FastMCP, Pydantic, psycopg 3 |
| Web app | Módulos ES sin dependencias en el navegador, Server-Sent Events, política de seguridad de contenido estricta |
| Datos | PostgreSQL 16, Blob Storage, Storage Queues, Azure AI Search |
| IA | Gemini y Groq, con prompts versionados, salidas validadas y evaluación continua |
| Plataforma | Azure Container Apps, KEDA, Key Vault, Application Insights, Bicep, Azure Developer CLI |
| Entrega | GitHub Actions con credenciales federadas, Docker, Dependabot, CodeQL |
| Análisis | Power BI en formato PBIP (TMDL y PBIR) |

## Empezar

Con Docker y una clave de [Gemini](https://aistudio.google.com/apikey) o [Groq](https://console.groq.com/keys):

```bash
cp .env.example .env        # agrega tu clave
docker compose up --build
```

Abre <http://localhost:8000> y entra como `supervisor` con la contraseña `cambiar-al-ingresar`. Con [uv](https://docs.astral.sh/uv/)
instalado, este comando genera once expedientes de prueba en PDF:

```bash
cd src/backend && uv run python -m tests.documentos ~/expedientes-de-prueba
```

Para publicarlo en Azure, sigue la guía de [despliegue](docs/despliegue.md).

## Estructura

```text
src/
  backend/        API, asistente, procesador y tareas programadas
    app/
      acceso/       cuentas y sesiones
      api/          endpoints HTTP
      asistente/    grafo de LangGraph, controles de entrada y salida, búsqueda
      db/           conexión, migraciones y roles
      expedientes/  dominio, extracción, reglas, pipeline y procesador
      modelos/      proveedores de IA: errores, reintentos, respaldo y circuito
      prompting/    catálogo de prompts versionados
      tareas/       evaluación en línea y retención
    evals/        evaluación del asistente con preguntas de referencia y ataques
    tests/        pruebas unitarias y de integración, y generador de documentos
  gateway/        gateway MCP de solo lectura
  ingesta/        carga de la base de conocimiento
  web/            web app
infra/            Bicep: plataforma y una plantilla por servicio
observability/    consultas y alertas de Application Insights
analytics/        modelo y reporte de Power BI
docs/             guías y decisiones de arquitectura
```

## Calidad

Cada *pull request* pasa por los mismos controles, que también se pueden ejecutar en local:

- **Más de 300 pruebas.** Las de integración usan PostgreSQL y Azurite reales, y once expedientes recorren el pipeline completo.
- **Contratos verificados**: qué puede leer y escribir cada rol de la base de datos, las columnas de Power BI frente a sus vistas y las
  alertas frente a los registros que emite el código.
- **Cobertura mínima de 85 %** en el backend y el gateway, mypy en modo estricto, Ruff y ESLint.
- **Infraestructura e imágenes**: Bicep se compila y se revisa, y la plataforma se construye y se inicia completa.
- **Seguridad**: CodeQL en cada cambio, dependencias fijadas y acciones de GitHub fijadas por *commit*.

## Documentación

- [Arquitectura](docs/arquitectura.md) y [decisiones](docs/arquitectura.md#decisiones)
- [Desarrollo](docs/desarrollo.md): ejecutar, probar y extender
- [Despliegue en Azure](docs/despliegue.md)
- [Operación](docs/operacion.md): cuentas, claves, registros, alertas y costos
- [Reporte de Power BI](analytics/powerbi/README.md)
- [Historial de cambios](CHANGELOG.md)
