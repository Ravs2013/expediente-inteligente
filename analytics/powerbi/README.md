# Reporte de Power BI

Proyecto PBIP: el modelo semántico está en TMDL y el reporte en PBIR, así que cada cambio se revisa como código.

| Página | Qué responde |
|---|---|
| Resumen | Cuánto entra, cuánto se resuelve sin intervención, qué reglas generan excepciones y si se cumple el plazo |
| Flujo y SLA | Ciclo por proceso y canal, procesamiento directo y cumplimiento del plazo por semana |
| Calidad de la extracción | Exactitud por campo y por formato del documento, y documentos que necesitaron revisión |
| Capacidad y clientes | Expedientes por analista, horas liberadas y ahorro mensual estimado para los clientes |
| Pipeline y proveedores de IA | Duración por etapa, llamadas y fallas por proveedor, y lecturas que resolvió el respaldo |
| Asistente IA | Preguntas por intención, herramientas consultadas, latencia, fundamentación, relevancia y valoraciones |
| Detalle de expedientes | Un registro por expediente, con los mismos filtros |

Las horas liberadas comparan el trabajo registrado en la plataforma con los *minutos de referencia* de cada proceso, un supuesto que se
ajusta en [`dominio.py`](../../src/backend/app/expedientes/dominio.py). La medida lo indica en su descripción.

## Modelo

Cada tabla importa una vista del esquema `bi` de PostgreSQL. Las vistas no incluyen datos que identifiquen a los clientes ni el texto de las
conversaciones.

```mermaid
flowchart LR
    Calendario --> Expedientes & Turnos & Llamadas
    Procesos --> Expedientes
    Expedientes --> Documentos & Etapas
    Documentos --> Campos
    Turnos --> Herramientas & Valoraciones
```

## Publicar

PostgreSQL solo acepta conexiones de servicios de Azure. Por eso los datos los actualiza Power BI Service y no hace falta abrir el firewall
para ningún equipo.

1. **Dar acceso de lectura** a la cuenta de Microsoft Entra que actualizará los datos. La API crea su rol, limitado a las vistas `bi`:

   ```bash
   azd env set LECTORES_BI "$(az ad signed-in-user show --query "join('|', [userPrincipalName, id])" --output tsv)"
   azd deploy backend
   ```

   Si el despliegue lo hace GitHub Actions, guarda ese mismo valor en la variable `LECTORES_BI` del repositorio y ejecuta el flujo. Varias
   cuentas se separan con comas.

2. **Publicar desde Power BI Desktop**: abre `ExpedienteInteligente.pbip` y elige *Inicio, Publicar*. Las tablas aparecen vacías: los datos
   se cargan en el siguiente paso.

3. **Conectar en Power BI Service**: en el modelo semántico *ExpedienteInteligente*, abre *Configuración*.
   - *Parámetros*: en `Servidor`, el resultado de `azd env get-value POSTGRES_HOST`; en `BaseDatos`, `expediente`.
   - *Credenciales del origen de datos*: método OAuth2, con la cuenta del primer paso.
   - *Actualizar*: ejecuta una actualización y, si la necesitas, programa las siguientes.

| Mensaje | Causa |
|---|---|
| `role "..." does not exist` | La API todavía no crea el rol. Lo hace al arrancar, después del despliegue del primer paso |
| `permission denied for schema bi` | La cuenta de las credenciales no es la que está en `LECTORES_BI` |
| Tiempo de espera agotado en Power BI Desktop | Es lo esperado al actualizar desde el equipo: los datos se actualizan en Power BI Service |

## Verificar los cambios

```bash
python analytics/powerbi/validar.py
```

El script encuentra referencias a columnas o medidas que no existen y nombres que Power BI no admite. Además, una prueba de integración del
backend comprueba que cada columna del modelo exista en su vista. Ambas corren en cada *pull request*.
