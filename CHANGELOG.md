# Historial de cambios

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones, [Semantic
Versioning](https://semver.org/lang/es/).

## [1.0.0] - 2026-12-29

### Agregado

- **Pipeline de expedientes**: recepción con inspección de cada PDF, cola, clasificación, extracción con evidencia verificada, reglas y
  recomendación, para préstamo personal, compra de deuda, endoso de seguro y reclamos.
- **Web app**: bandeja, ingreso de expedientes, línea de tiempo en vivo, revisión y corrección de campos, decisión, asistente, indicadores,
  estado de la plataforma y administración de cuentas.
- **Asistente IA**: consultas exactas por un gateway MCP de solo lectura, búsqueda en políticas y normativa, citas y verificación de cada
  respuesta.
- **Resiliencia de los proveedores de IA**: errores tipados, reintentos con espera creciente, respaldo automático entre Gemini y Groq, y
  circuito por proveedor.
- **Seguridad**: cuentas con Argon2id y sesiones firmadas, tres roles, datos personales enmascarados, auditoría, una identidad administrada
  por componente y secretos en Key Vault.
- **Prompts versionados** y salidas estructuradas validadas, con evaluación antes de publicar y en producción.
- **Infraestructura** en Bicep con Azure Developer CLI, y entrega continua con GitHub Actions.
- **Observabilidad**: trazas, métricas, tablero técnico y alertas en Application Insights.
- **Reporte de Power BI** de siete páginas sobre vistas de PostgreSQL.
