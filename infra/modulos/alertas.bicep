// Alertas por correo sobre Application Insights. Cada una ejecuta una consulta de observability/alertas y avisa si devuelve filas.

param location string
param tags object
param appInsightsId string
param correos string[]

var alertas = [
  {
    nombre: 'errores-api'
    severidad: 1
    cada: 'PT5M'
    ventana: 'PT15M'
    titulo: 'La API responde con errores 5xx'
    consulta: loadTextContent('../../observability/alertas/errores-api.kql')
  }
  {
    nombre: 'expedientes-no-procesados'
    severidad: 1
    cada: 'PT5M'
    ventana: 'PT15M'
    titulo: 'Hay expedientes que no se pudieron procesar'
    consulta: loadTextContent('../../observability/alertas/expedientes-no-procesados.kql')
  }
  {
    nombre: 'circuito-abierto'
    severidad: 2
    cada: 'PT5M'
    ventana: 'PT15M'
    titulo: 'Un proveedor de IA está en pausa'
    consulta: loadTextContent('../../observability/alertas/circuito-abierto.kql')
  }
  {
    nombre: 'fallas-gateway'
    severidad: 2
    cada: 'PT5M'
    ventana: 'PT15M'
    titulo: 'El gateway MCP no logra consultar PostgreSQL'
    consulta: loadTextContent('../../observability/alertas/fallas-gateway.kql')
  }
  {
    nombre: 'bloqueos-guardrails'
    severidad: 2
    cada: 'PT15M'
    ventana: 'PT1H'
    titulo: 'Pico de bloqueos en los guardrails del asistente'
    consulta: loadTextContent('../../observability/alertas/bloqueos-guardrails.kql')
  }
  {
    nombre: 'latencia-asistente'
    severidad: 3
    cada: 'PT15M'
    ventana: 'PT1H'
    titulo: 'El asistente tarda más de 25 segundos'
    consulta: loadTextContent('../../observability/alertas/latencia-asistente.kql')
  }
  {
    nombre: 'fundamentacion-baja'
    severidad: 3
    cada: 'PT1H'
    ventana: 'P1D'
    titulo: 'Bajó la fundamentación de las respuestas del asistente'
    consulta: loadTextContent('../../observability/alertas/fundamentacion-baja.kql')
  }
  {
    nombre: 'costo-diario'
    severidad: 3
    cada: 'PT1H'
    ventana: 'P1D'
    titulo: 'El costo diario de los modelos supera el límite'
    consulta: loadTextContent('../../observability/alertas/costo-diario.kql')
  }
]

resource correo 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-expediente'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'expediente'
    enabled: true
    emailReceivers: [for (direccion, i) in correos: { name: 'correo-${i}', emailAddress: trim(direccion), useCommonAlertSchema: true }]
  }
}

resource reglas 'Microsoft.Insights/scheduledQueryRules@2023-12-01' = [
  for alerta in alertas: {
    name: 'alerta-${alerta.nombre}'
    location: location
    tags: tags
    kind: 'LogAlert'
    properties: {
      displayName: 'Expediente Inteligente: ${alerta.titulo}'
      severity: alerta.severidad
      enabled: true
      evaluationFrequency: alerta.cada
      windowSize: alerta.ventana
      scopes: [appInsightsId]
      autoMitigate: true
      criteria: {
        allOf: [
          {
            query: alerta.consulta
            timeAggregation: 'Count'
            operator: 'GreaterThan'
            threshold: 0
            failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
          }
        ]
      }
      actions: { actionGroups: [correo.id] }
    }
  }
]
