# Desarrollo

Hace falta [Docker](https://docs.docker.com/get-docker/), [uv](https://docs.astral.sh/uv/) (instala Python 3.12 por su cuenta) y Node.js 22
o posterior para la web app.

## Ejecutar la plataforma completa

```bash
cp .env.example .env            # agrega al menos una clave: Gemini o Groq
docker compose up --build
```

La web app queda en <http://localhost:8000>. La primera cuenta es `supervisor` con la contraseña `cambiar-al-ingresar`, que se reemplaza al
entrar. La documentación de la API está en <http://localhost:8000/docs>.

En local no hay índice de búsqueda: el asistente responde sobre los expedientes, no sobre las políticas. Para incluirlas, define
`AZURE_SEARCH_ENDPOINT` en el servicio `api` con un índice cargado por `src/ingesta`.

### Documentos de prueba

El repositorio no guarda PDF: los genera, con fechas relativas al día actual y una marca de agua que los identifica como sintéticos.

```bash
cd src/backend
uv run python -m tests.documentos ~/expedientes-de-prueba
```

Cada carpeta es un expediente con sus documentos y un `solicitud.json` con los datos del formulario y el resultado esperado. Los once casos
cubren el camino directo y las excepciones: boleta alterada, titular distinto, escaneos, póliza insuficiente y archivos dañados.

## Trabajar en un servicio

Cada servicio de `src/` es independiente, con sus dependencias, su imagen y sus pruebas.

```bash
docker compose up --detach --wait postgres azurite

cd src/backend                  # o src/gateway, src/ingesta
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest --cov
```

Las pruebas de integración usan PostgreSQL y Azurite reales, con una base nueva por prueba, y dobles HTTP de los proveedores de IA: no
necesitan claves ni consumen cuota. Sin los contenedores se omiten; en integración continua son obligatorias. Para otro servidor de
PostgreSQL, define `PGHOST`, `PGPORT`, `PGUSER` y `PGPASSWORD`.

La web app no se compila. Para revisarla:

```bash
cd src/web
npm ci && npm run lint && npm test
```

Para ejecutar la API con recarga automática, detén su contenedor (`docker compose stop api`) y crea `src/backend/.env`:

```ini
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_SSLMODE=disable
AZURE_STORAGE_CONNECTION_STRING=AccountName=local;AccountKey=bG9jYWw=;BlobEndpoint=http://127.0.0.1:10000/local;QueueEndpoint=http://127.0.0.1:10001/local
JWT_SIGNING_KEY=solo-para-desarrollo-local-0123456789
SAL_SEUDONIMOS=solo-para-desarrollo-local
SUPERVISOR_INICIAL_CLAVE=cambiar-al-ingresar
MCP_GATEWAY_API_KEY=solo-para-desarrollo-local
GEMINI_API_KEY=
GROQ_API_KEY=
```

```bash
uv run uvicorn --factory app.main:app --reload
```

## Cambios frecuentes

**Un tipo de documento.** Se declara en `TIPOS` (`app/expedientes/dominio.py`) con sus campos: de ahí salen el esquema de extracción, las
etiquetas de la web app y el catálogo de Power BI. Sus reglas van en un módulo de `app/expedientes/reglas`, y su caso de prueba en
`tests/documentos`.

**Una regla o un parámetro de política.** Las reglas son funciones sin red ni base de datos: reciben los documentos leídos y devuelven su
resultado con el detalle y la norma. Los umbrales están al final de `dominio.py`.

**La base de datos.** Crea `app/db/sql/V<N>__descripcion.sql` con el siguiente número. Un archivo aplicado no se edita: el migrador se
detiene si su contenido cambió. Las vistas se modifican en `R__vistas_de_lectura.sql`. La versión anterior sigue atendiendo mientras se
despliega la nueva, así que una columna se elimina recién en la versión siguiente a la que deja de usarla.

**Una herramienta del asistente.** Va en `src/gateway/gateway/herramientas.py`, con su consulta sobre una vista `mcp` y sus roles en
`permisos.py`. Sin permisos declarados nadie puede usarla.

**Un prompt.** Copia la versión vigente como `plantillas/<nombre>/v<N>.yaml` con `activa: false`, pruébala con
`PROMPT_VERSIONES=<nombre>=<N>` y, si mejora, activa la nueva y desactiva la anterior.

**Un modelo.** Cambia la variable `MODELO_*` correspondiente de `app/config.py`. En Azure se hace sin publicar código, con
`BACKEND_AJUSTES`.

## Evaluar el asistente

Las pruebas unitarias no miden la calidad de las respuestas. Eso lo hace `src/backend/evals` contra una API en marcha, con preguntas de
referencia, ataques y los mínimos de `umbrales.yaml`:

```bash
export EVAL_USUARIO=supervisor
read -rsp "Contraseña: " EVAL_CLAVE && export EVAL_CLAVE

uv run python -m evals.asistente --sin-indice                 # API local
uv run python -m evals.asistente --url https://... --jueces   # ambiente publicado, con fundamentación y relevancia
uv run python -m evals.prompts --versiones 1 2                # dos versiones del prompt del router
uv run python -m evals.recuperacion                           # búsqueda en la base de conocimiento
```

El flujo *Evaluación del asistente* de GitHub Actions ejecuta lo mismo contra un ambiente publicado.

## Convenciones

- El dominio y los nombres propios están en español. Los términos de los frameworks y de Azure se conservan en inglés.
- Los comentarios explican por qué, no qué. Las decisiones con alternativas se registran en [`docs/adr`](adr).
- `ruff.toml` define el estilo de Python para todos los servicios, y mypy se ejecuta en modo estricto.
- Las dependencias se fijan en `uv.lock` y `package-lock.json`; Dependabot propone las actualizaciones.
