// Gateway MCP: acceso de solo lectura del asistente a los datos de los expedientes (azd deploy gateway).
// Solo tiene ingreso interno: lo alcanza la API dentro del ambiente de Container Apps.

import { datos, nombresDe } from 'compartido.bicep'

param location string = resourceGroup().location

@description('Imagen que publicó azd.')
param imagen string
param entorno string
param postgresHost string

@description('0: escala a cero sin uso. La primera consulta después de una pausa espera a que arranque el contenedor.')
param replicasMinimas int

var n = nombresDe(resourceGroup().id)
var secretosDeKeyVault = ['gateway-api-key', 'sal-seudonimos']

resource ambiente 'Microsoft.App/managedEnvironments@2025-07-01' existing = { name: n.contenedores }
resource registro 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = { name: n.registro }
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: n.secretos }
resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = { name: n.appInsights }
resource identidad 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: n.idGateway }

resource gateway 'Microsoft.App/containerApps@2025-07-01' = {
  name: n.gateway
  location: location
  tags: union(resourceGroup().tags, { 'azd-service-name': 'gateway' })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identidad.id}': {} }
  }
  properties: {
    environmentId: ambiente.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 8080, transport: 'http', allowInsecure: false }
      registries: [{ server: registro.properties.loginServer, identity: identidad.id }]
      secrets: concat(
        map(secretosDeKeyVault, s => { name: s, keyVaultUrl: '${vault.properties.vaultUri}secrets/${s}', identity: identidad.id }),
        [{ name: 'appinsights', value: appInsights.properties.ConnectionString }]
      )
    }
    template: {
      containers: [
        {
          name: 'gateway'
          image: imagen
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'ENTORNO', value: entorno }
            { name: 'AZURE_CLIENT_ID', value: identidad.properties.clientId }
            { name: 'POSTGRES_HOST', value: postgresHost }
            { name: 'POSTGRES_DB', value: datos.baseDeDatos }
            { name: 'POSTGRES_USER', value: identidad.name }
            { name: 'GATEWAY_API_KEYS', secretRef: 'gateway-api-key' }
            { name: 'SAL_SEUDONIMOS', secretRef: 'sal-seudonimos' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights' }
          ]
          probes: [
            { type: 'Startup', httpGet: { path: '/healthz', port: 8080 }, periodSeconds: 3, failureThreshold: 30 }
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8080 }, periodSeconds: 30, failureThreshold: 3 }
          ]
        }
      ]
      scale: {
        minReplicas: replicasMinimas
        maxReplicas: 3
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '30' } } }]
      }
    }
  }
}
