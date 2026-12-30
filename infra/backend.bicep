// Backend (azd deploy backend): API con la web app y el asistente, procesador de expedientes y tareas programadas.
//
// Los cuatro procesos comparten la imagen, con comandos distintos, y se actualizan en un solo despliegue: nunca corren
// versiones diferentes del mismo código.

import { datos, nombresDe } from 'compartido.bicep'

param location string = resourceGroup().location

@description('Imagen que publicó azd.')
param imagen string
param entorno string
param postgresHost string
param searchEndpoint string

@description('Personas que leen las vistas de Power BI, como "usuario@dominio|object-id", separadas por comas.')
param lectoresBi string

@description('0: la API y el procesador escalan a cero sin uso. La primera visita después de una pausa espera el arranque.')
param replicasMinimas int

@description('Variables de src/backend/app/config.py que cambian su valor por defecto, por ejemplo {"MODELO_CHAT": "groq:openai/gpt-oss-120b"}.')
param ajustes object

var n = nombresDe(resourceGroup().id)
var esProduccion = entorno == 'prod'
var recursos = esProduccion ? { cpu: json('1.0'), memory: '2Gi' } : { cpu: json('0.5'), memory: '1Gi' }

resource ambiente 'Microsoft.App/managedEnvironments@2025-07-01' existing = { name: n.contenedores }
resource registro 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = { name: n.registro }
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: n.secretos }
resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = { name: n.appInsights }
resource idApi 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: n.idApi }
resource idProcesador 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: n.idProcesador }
resource idGateway 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: n.idGateway }
resource gateway 'Microsoft.App/containerApps@2025-07-01' existing = { name: n.gateway }

// ------------------------------------------------------------------ configuración
var clavesDeModelos = ['gemini-api-key', 'groq-api-key']
var secretosDeLaApi = union(clavesDeModelos, ['jwt-signing-key', 'sal-seudonimos', 'gateway-api-key', 'supervisor-inicial-clave'])
var secretoAppInsights = [{ name: 'appinsights', value: appInsights.properties.ConnectionString }]

var comunes = concat(
  [
    { name: 'ENTORNO', value: entorno }
    { name: 'POSTGRES_HOST', value: postgresHost }
    { name: 'POSTGRES_DB', value: datos.baseDeDatos }
    { name: 'AZURE_STORAGE_ACCOUNT_NAME', value: n.almacenamiento }
    { name: 'CONTENEDOR_EXPEDIENTES', value: datos.contenedorExpedientes }
    { name: 'COLA_EXPEDIENTES', value: datos.colaEntrantes }
    { name: 'GEMINI_API_KEY', secretRef: 'gemini-api-key' }
    { name: 'GROQ_API_KEY', secretRef: 'groq-api-key' }
    { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights' }
  ],
  map(items(ajustes), a => { name: a.key, value: string(a.value) })
)
var entornoApi = concat(comunes, [
  { name: 'AZURE_CLIENT_ID', value: idApi.properties.clientId }
  { name: 'POSTGRES_USER', value: idApi.name }
])
var entornoProcesador = concat(comunes, [
  { name: 'AZURE_CLIENT_ID', value: idProcesador.properties.clientId }
  { name: 'POSTGRES_USER', value: idProcesador.name }
])

// ------------------------------------------------------------------ API, web app y asistente
resource api 'Microsoft.App/containerApps@2025-07-01' = {
  name: n.api
  location: location
  tags: union(resourceGroup().tags, { 'azd-service-name': 'backend' })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${idApi.id}': {} }
  }
  properties: {
    environmentId: ambiente.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8000, transport: 'auto', allowInsecure: false }
      registries: [{ server: registro.properties.loginServer, identity: idApi.id }]
      secrets: concat(map(secretosDeLaApi, s => { name: s, keyVaultUrl: '${vault.properties.vaultUri}secrets/${s}', identity: idApi.id }), secretoAppInsights)
    }
    template: {
      containers: [
        {
          name: 'api'
          image: imagen
          resources: recursos
          env: concat(entornoApi, [
            { name: 'JWT_SIGNING_KEY', secretRef: 'jwt-signing-key' }
            { name: 'SAL_SEUDONIMOS', secretRef: 'sal-seudonimos' }
            { name: 'SUPERVISOR_INICIAL_CLAVE', secretRef: 'supervisor-inicial-clave' }
            { name: 'MCP_GATEWAY_URL', value: 'https://${gateway.properties.configuration.ingress.fqdn}/mcp' }
            { name: 'MCP_GATEWAY_API_KEY', secretRef: 'gateway-api-key' }
            { name: 'AZURE_SEARCH_ENDPOINT', value: searchEndpoint }
            // Roles de PostgreSQL que la API crea para las demás identidades (app/db/roles.py)
            { name: 'PG_ROL_PROCESADOR', value: '${idProcesador.name}|${idProcesador.properties.principalId}' }
            { name: 'PG_ROL_GATEWAY', value: '${idGateway.name}|${idGateway.properties.principalId}' }
            { name: 'PG_LECTORES_BI', value: lectoresBi }
          ])
          probes: [
            { type: 'Startup', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 5, failureThreshold: 36 } // incluye las migraciones
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 30, failureThreshold: 3 }
            { type: 'Readiness', httpGet: { path: '/readyz', port: 8000 }, periodSeconds: 15, timeoutSeconds: 5, failureThreshold: 3 }
          ]
        }
      ]
      scale: {
        minReplicas: replicasMinimas
        maxReplicas: esProduccion ? 5 : 2
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '20' } } }]
      }
    }
  }
}

// ------------------------------------------------------------------ procesador de expedientes
resource procesador 'Microsoft.App/containerApps@2025-07-01' = {
  name: n.procesador
  location: location
  tags: resourceGroup().tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${idProcesador.id}': {} }
  }
  properties: {
    environmentId: ambiente.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: registro.properties.loginServer, identity: idProcesador.id }]
      secrets: concat(
        map(clavesDeModelos, s => { name: s, keyVaultUrl: '${vault.properties.vaultUri}secrets/${s}', identity: idProcesador.id }),
        secretoAppInsights
      )
    }
    template: {
      terminationGracePeriodSeconds: 60 // al apagarse termina los expedientes en curso
      containers: [
        {
          name: 'procesador'
          image: imagen
          command: ['python', '-m', 'app.expedientes.procesador']
          resources: recursos
          env: entornoProcesador
        }
      ]
      scale: {
        minReplicas: replicasMinimas
        maxReplicas: esProduccion ? 5 : 2
        pollingInterval: 10
        cooldownPeriod: 300
        rules: [
          {
            name: 'expedientes-en-cola'
            azureQueue: { accountName: n.almacenamiento, queueName: datos.colaEntrantes, queueLength: 2, identity: idProcesador.id }
          }
        ]
      }
    }
  }
}

// ------------------------------------------------------------------ tareas programadas (horarios en UTC; Lima es UTC-5)
var tareas = [
  { nombre: n.jobRetencion, modulo: 'app.tareas.retencion', horario: '30 8 * * *' }
  { nombre: n.jobEvaluacion, modulo: 'app.tareas.evaluacion', horario: '15 * * * *' }
]

resource jobs 'Microsoft.App/jobs@2025-07-01' = [
  for tarea in tareas: {
    name: tarea.nombre
    location: location
    tags: resourceGroup().tags
    identity: {
      type: 'UserAssigned'
      userAssignedIdentities: { '${idApi.id}': {} }
    }
    properties: {
      environmentId: ambiente.id
      workloadProfileName: 'Consumption'
      configuration: {
        triggerType: 'Schedule'
        scheduleTriggerConfig: { cronExpression: tarea.horario, parallelism: 1, replicaCompletionCount: 1 }
        replicaTimeout: 1800
        replicaRetryLimit: 1
        registries: [{ server: registro.properties.loginServer, identity: idApi.id }]
        secrets: concat(map(clavesDeModelos, s => { name: s, keyVaultUrl: '${vault.properties.vaultUri}secrets/${s}', identity: idApi.id }), secretoAppInsights)
      }
      template: {
        containers: [
          {
            name: 'tarea'
            image: imagen
            command: ['python', '-m', tarea.modulo]
            resources: { cpu: json('0.5'), memory: '1Gi' }
            env: entornoApi
          }
        ]
      }
    }
  }
]

output WEB_URL string = 'https://${api.properties.configuration.ingress.fqdn}'
output API_NAME string = api.name
output PROCESADOR_NAME string = procesador.name
