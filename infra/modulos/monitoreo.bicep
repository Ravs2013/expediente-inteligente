// Log Analytics y Application Insights: trazas, métricas y registros de todos los servicios.

param location string
param tags object
param nombreLogAnalytics string
param nombreAppInsights string
param diasDeRetencion int

@description('Tope diario de ingesta en GB: acota el costo si un servicio registra de más.')
param topeDiarioGb int = 2

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: nombreLogAnalytics
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: diasDeRetencion
    features: { enableLogAccessUsingOnlyResourcePermissions: true }
    workspaceCapping: { dailyQuotaGb: topeDiarioGb }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: nombreAppInsights
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    RetentionInDays: diasDeRetencion
    IngestionMode: 'LogAnalytics'
  }
}

output logAnalyticsNombre string = logAnalytics.name
output appInsightsId string = appInsights.id
