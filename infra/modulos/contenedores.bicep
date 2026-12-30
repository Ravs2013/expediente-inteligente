// Ambiente de Container Apps con perfil de consumo: cobra por uso y puede escalar a cero.

param location string
param tags object
param nombre string
param logAnalyticsNombre string

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsNombre
}

resource ambiente 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: nombre
  location: location
  tags: tags
  properties: {
    // El modo Express no admite secretos por referencia a Key Vault ni jobs. El modo no se puede cambiar después.
    environmentMode: 'WorkloadProfiles'
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}
