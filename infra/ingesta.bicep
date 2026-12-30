// Ingesta de la base de conocimiento: job diario que sincroniza los documentos con el índice de búsqueda (azd deploy ingesta).

import { datos, nombresDe } from 'compartido.bicep'

param location string = resourceGroup().location

@description('Imagen que publicó azd.')
param imagen string
param searchEndpoint string

@description('Horario en UTC. Por defecto, 02:00 en Lima.')
param horario string = '0 7 * * *'

var n = nombresDe(resourceGroup().id)

resource ambiente 'Microsoft.App/managedEnvironments@2025-07-01' existing = { name: n.contenedores }
resource registro 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = { name: n.registro }
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: n.secretos }
resource identidad 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: n.idIngesta }

resource ingesta 'Microsoft.App/jobs@2025-07-01' = {
  name: n.jobIngesta
  location: location
  tags: union(resourceGroup().tags, { 'azd-service-name': 'ingesta' })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identidad.id}': {} }
  }
  properties: {
    environmentId: ambiente.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      scheduleTriggerConfig: { cronExpression: horario, parallelism: 1, replicaCompletionCount: 1 }
      replicaTimeout: 1800
      replicaRetryLimit: 1
      registries: [{ server: registro.properties.loginServer, identity: identidad.id }]
      secrets: [{ name: 'gemini-api-key', keyVaultUrl: '${vault.properties.vaultUri}secrets/gemini-api-key', identity: identidad.id }]
    }
    template: {
      containers: [
        {
          name: 'ingesta'
          image: imagen
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AZURE_CLIENT_ID', value: identidad.properties.clientId }
            { name: 'AZURE_SEARCH_ENDPOINT', value: searchEndpoint }
            { name: 'AZURE_STORAGE_ACCOUNT_NAME', value: n.almacenamiento }
            { name: 'CONTENEDOR_CONOCIMIENTO', value: datos.contenedorConocimiento }
            { name: 'GEMINI_API_KEY', secretRef: 'gemini-api-key' }
          ]
        }
      ]
    }
  }
}

output JOB_INGESTA_NAME string = ingesta.name
