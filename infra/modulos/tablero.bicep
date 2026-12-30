// Tablero técnico en Azure Monitor (Application Insights > Workbooks), con las consultas de observability/consultas.
// Los indicadores del negocio están en Power BI.

param location string
param tags object
param appInsightsId string

func texto(markdown string) object => { type: 1, content: { json: markdown } }

func grafico(titulo string, kql string, visualizacion string) object => {
  type: 3
  customWidth: '50'
  content: {
    version: 'KqlItem/1.0'
    title: titulo
    query: kql
    visualization: visualizacion
    size: 0
    queryType: 0
    resourceType: 'microsoft.insights/components'
    timeContext: { durationMs: 604800000 } // 7 días
  }
}

var elementos = [
  texto('## Expediente Inteligente: operación técnica\nÚltimos 7 días de la API, el pipeline y el asistente.')
  grafico('API por ruta', loadTextContent('../../observability/consultas/plataforma/api-por-ruta.kql'), 'table')
  grafico('Expedientes procesados por hora', loadTextContent('../../observability/consultas/pipeline/expedientes-procesados.kql'), 'barchart')
  grafico('Fallas de los proveedores de IA', loadTextContent('../../observability/consultas/pipeline/fallas-de-proveedor.kql'), 'table')
  grafico('Turnos del asistente por intención', loadTextContent('../../observability/consultas/asistente/turnos-por-intencion.kql'), 'barchart')
  grafico('Latencia del asistente (ms)', loadTextContent('../../observability/consultas/asistente/latencia.kql'), 'timechart')
  grafico('Costo estimado por día (USD)', loadTextContent('../../observability/consultas/asistente/costo-por-dia.kql'), 'barchart')
  grafico('Calidad de las respuestas', loadTextContent('../../observability/consultas/asistente/calidad.kql'), 'linechart')
  grafico('Bloqueos de los guardrails', loadTextContent('../../observability/consultas/seguridad/bloqueos.kql'), 'table')
]

resource tablero 'Microsoft.Insights/workbooks@2023-06-01' = {
  name: guid(resourceGroup().id, 'operacion-tecnica')
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: 'Expediente Inteligente: operación técnica'
    category: 'workbook'
    sourceId: appInsightsId
    serializedData: string({ version: 'Notebook/1.0', items: elementos, fallbackResourceIds: [appInsightsId] })
  }
}
