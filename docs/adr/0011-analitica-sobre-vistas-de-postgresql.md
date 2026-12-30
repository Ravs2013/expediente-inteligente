# 0011. Power BI lee vistas de PostgreSQL preparadas para el análisis

**Estado:** aceptada

## Contexto

Application Insights responde preguntas técnicas: latencia, errores, consumo. La gestión necesita otras, como el procesamiento directo, el
cumplimiento del plazo o la calidad de la extracción por campo, con filtros por periodo, proceso y canal.

## Decisión

- El esquema `bi` publica una vista por tabla del modelo, con nombres de negocio en español y fechas en hora de Lima. No incluye datos que
  identifiquen a los clientes ni textos de conversaciones.
- Cada lector entra con su cuenta de Microsoft Entra y un rol limitado a ese esquema.
- El reporte es un proyecto PBIP dentro del repositorio: el modelo en TMDL y las páginas en PBIR se revisan como código.
- Dos controles automáticos protegen el contrato: un script verifica las referencias del modelo y del reporte, y una prueba de integración
  compara las columnas del modelo con las de las vistas.

## Alternativas

- **Un almacén de datos aparte**: separa la carga analítica de la operativa. Con el volumen actual, una actualización programada sobre las
  vistas cuesta segundos; el esquema `bi` permite mover el origen sin cambiar el reporte.

## Consecuencias

- El reporte y la web app muestran las mismas cifras, porque parten de los mismos registros.
- Power BI importa los datos: el reporte está tan actualizado como su última actualización.
