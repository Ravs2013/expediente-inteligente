# Operación

Los comandos usan estos nombres, que sirven tanto si el ambiente se publicó desde un equipo como desde GitHub Actions:

```bash
GRUPO=rg-<ambiente>
app() { az containerapp list --resource-group "$GRUPO" --query "[?starts_with(name, 'ca-$1-')].name" --output tsv; }
job() { az containerapp job list --resource-group "$GRUPO" --query "[?starts_with(name, 'job-$1-')].name" --output tsv; }
```

## Estado

La vista *Plataforma* de la web app muestra cada componente, los expedientes en cola y el estado de los proveedores de IA. Es el primer
lugar donde mirar: si un proveedor está en pausa, indica la causa y cuándo se vuelve a probar.

## Cuentas

Un supervisor las administra en *Cuentas*: crea, cambia el rol, desactiva y restablece contraseñas. Desactivar una cuenta o cambiar su
contraseña cierra sus sesiones.

Si nadie puede entrar como supervisor, la contraseña se restablece desde el contenedor. La aplicación debe estar encendida: abre antes la
web app.

```bash
az containerapp exec --resource-group "$GRUPO" --name "$(app api)" --command "python -m app.cli usuarios restablecer supervisor"
```

## Claves de los proveedores

```bash
read -rsp "Clave nueva de Gemini: " CLAVE && azd env set GEMINI_API_KEY "$CLAVE"; unset CLAVE
azd provision
```

El cambio llega a los servicios en un máximo de 30 minutos, cuando Container Apps vuelve a leer Key Vault. Si publica GitHub Actions,
actualiza el secreto del repositorio y ejecuta el flujo *Publicación*. El valor `sin-configurar` desactiva un proveedor.

## Registros

Los servicios escriben JSON con el identificador de cada solicitud, el mismo que la API devuelve en la cabecera `X-Request-Id`.

```bash
az containerapp logs show --resource-group "$GRUPO" --name "$(app api)" --tail 100 --follow          # o procesador, gateway
az containerapp job execution list --resource-group "$GRUPO" --name "$(job ingesta)" --output table  # o evaluacion, retencion
```

Application Insights reúne trazas, registros y métricas. El libro *Expediente Inteligente: operación técnica* resume los últimos siete días,
y [`observability/consultas`](../observability/consultas) tiene más consultas para pegar en *Registros*.

## Expedientes con error

Un expediente queda en error si su causa no se resuelve repitiendo, como una clave rechazada, o si falló tres veces. Su línea de tiempo
muestra la causa y qué hacer. Una vez resuelta, *Reintentar* continúa desde los documentos que faltan.

El mensaje original pasa a la cola `expedientes-entrantes-no-procesados` como constancia. No hace falta moverlo: *Reintentar* envía uno
nuevo.

## Base de conocimiento

El job de ingesta corre cada madrugada y después de cada publicación. Solo procesa lo que cambió y retira del índice lo que ya no existe.
Hay dos formas de agregar documentos:

- **En el repositorio**: un archivo Markdown en `src/ingesta/conocimiento`, con su encabezado de tipo, fecha y fuente.
- **En Azure**: PDF, Word, Markdown o texto en el contenedor `conocimiento`. La carpeta define quién los puede consultar: `normativa` y
  `politicas`, todos; `interno`, supervisores y analistas.

```bash
CUENTA=$(az storage account list --resource-group "$GRUPO" --query "[0].name" --output tsv)
az storage blob upload --auth-mode login --account-name "$CUENTA" --container-name conocimiento --name politicas/tarifario.pdf --file tarifario.pdf
az containerapp job start --resource-group "$GRUPO" --name "$(job ingesta)"
```

## Alertas

Se crean si `CORREOS_DE_ALERTA` tiene valor. Cada una es una consulta de [`observability/alertas`](../observability/alertas).

| Alerta | Severidad | Qué revisar |
|---|---|---|
| Errores 5xx en la API | 1 | Registros de la API y estado de PostgreSQL |
| Expedientes no procesados | 1 | Línea de tiempo de cada expediente; suele ser la clave o la cuota de un proveedor |
| Proveedor de IA en pausa | 2 | Vista *Plataforma*: clave, cuota o caída del proveedor |
| Fallas del gateway | 2 | Registros del gateway y su rol en PostgreSQL |
| Pico de bloqueos | 2 | Consultas de `observability/consultas/seguridad` |
| Asistente lento | 3 | Latencia por proveedor y cambios recientes de modelo |
| Fundamentación baja | 3 | Respuestas con menor puntaje y cambios en los prompts o en la base de conocimiento |
| Costo de los modelos | 3 | Tokens por modelo y por operación |

## Costos

| Recurso | Cómo se cobra |
|---|---|
| Container Apps | Por uso. Con `REPLICAS_MINIMAS=0` no hay consumo sin actividad |
| AI Search y PostgreSQL | Por hora mientras existan |
| Container Registry | Por día, según su nivel |
| Storage, Key Vault y Application Insights | Por uso |
| Gemini y Groq | Según el plan contratado con cada proveedor |

Para una pausa larga, `az postgres flexible-server stop` detiene la base; Azure la vuelve a encender a los siete días. AI Search no se puede
pausar: para no pagar por él hay que eliminar el ambiente.

## Datos y recuperación

- **PostgreSQL**: respaldos automáticos de 7 días, o 35 en producción. Se restaura a un momento exacto con `az postgres flexible-server
  restore`.
- **PDF**: un archivo borrado se puede recuperar durante 14 días.
- **Conversaciones del asistente**: se eliminan después de 90 días sin actividad (`RETENCION_DIAS`).
