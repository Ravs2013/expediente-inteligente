// Permisos de mínimo privilegio, asignados sobre cada secreto, contenedor o cola en lugar del grupo de recursos.
//
//   identidad     secretos                          datos
//   ----------    ------------------------------    ------------------------------------------------------------------
//   api           todos                             lee el índice; lee y guarda PDF; envía a la cola y consulta su largo
//   procesador    claves de los proveedores de IA   lee PDF; consume la cola y descarta a la de no procesados
//   gateway       su clave y la sal                 ninguno en Azure (en PostgreSQL, solo las vistas mcp)
//   ingesta       clave de Gemini                   administra el índice; lee los documentos de conocimiento
//   operador      clave inicial del supervisor      carga documentos de conocimiento y consulta el índice
//
// Todas las identidades de servicio descargan imágenes del registro. El operador es la persona que aprovisiona el ambiente.

import { datos, nombresDe } from '../compartido.bicep'

param apiId string
param procesadorId string
param gatewayId string
param ingestaId string

@description('Object ID de la persona que opera el ambiente. Vacío: no se asigna (por ejemplo, en CI).')
param operadorId string

var n = nombresDe(resourceGroup().id)

resource registro 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = { name: n.registro }
resource busqueda 'Microsoft.Search/searchServices@2025-05-01' existing = { name: n.busqueda }
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: n.secretos }

resource cuenta 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: n.almacenamiento
  resource blobs 'blobServices' existing = { name: 'default' }
  resource colas 'queueServices' existing = { name: 'default' }
}

type Permiso = { identidad: string, rol: string, recurso: string }

// ------------------------------------------------------------------ imágenes
resource imagenes 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for identidad in [apiId, procesadorId, gatewayId, ingestaId]: {
    name: guid(registro.id, identidad, 'AcrPull')
    scope: registro
    properties: { principalId: identidad, principalType: 'ServicePrincipal', roleDefinitionId: roleDefinitions('AcrPull').id }
  }
]

// ------------------------------------------------------------------ secretos
var lecturas = [
  { identidad: apiId, secreto: 'jwt-signing-key' }
  { identidad: apiId, secreto: 'sal-seudonimos' }
  { identidad: apiId, secreto: 'gateway-api-key' }
  { identidad: apiId, secreto: 'supervisor-inicial-clave' }
  { identidad: apiId, secreto: 'gemini-api-key' }
  { identidad: apiId, secreto: 'groq-api-key' }
  { identidad: procesadorId, secreto: 'gemini-api-key' }
  { identidad: procesadorId, secreto: 'groq-api-key' }
  { identidad: gatewayId, secreto: 'gateway-api-key' }
  { identidad: gatewayId, secreto: 'sal-seudonimos' }
  { identidad: ingestaId, secreto: 'gemini-api-key' }
]

resource secretos 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = [for l in lecturas: { parent: vault, name: l.secreto }]

resource lecturaDeSecretos 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (l, i) in lecturas: {
    name: guid(secretos[i].id, l.identidad, 'Key Vault Secrets User')
    scope: secretos[i]
    properties: { principalId: l.identidad, principalType: 'ServicePrincipal', roleDefinitionId: roleDefinitions('Key Vault Secrets User').id }
  }
]

// ------------------------------------------------------------------ índice de búsqueda
var enBusqueda = [
  { identidad: apiId, rol: 'Search Index Data Reader' }
  { identidad: ingestaId, rol: 'Search Index Data Contributor' }
  { identidad: ingestaId, rol: 'Search Service Contributor' } // crea y actualiza la definición del índice
]

resource permisosEnBusqueda 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for p in enBusqueda: {
    name: guid(busqueda.id, p.identidad, p.rol)
    scope: busqueda
    properties: { principalId: p.identidad, principalType: 'ServicePrincipal', roleDefinitionId: roleDefinitions(p.rol).id }
  }
]

// ------------------------------------------------------------------ documentos
var enContenedores Permiso[] = [
  { identidad: apiId, rol: 'Storage Blob Data Contributor', recurso: datos.contenedorExpedientes }
  { identidad: procesadorId, rol: 'Storage Blob Data Reader', recurso: datos.contenedorExpedientes }
  { identidad: ingestaId, rol: 'Storage Blob Data Reader', recurso: datos.contenedorConocimiento }
]

resource contenedores 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' existing = [
  for p in enContenedores: { parent: cuenta::blobs, name: p.recurso }
]

resource permisosEnContenedores 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (p, i) in enContenedores: {
    name: guid(contenedores[i].id, p.identidad, p.rol)
    scope: contenedores[i]
    properties: { principalId: p.identidad, principalType: 'ServicePrincipal', roleDefinitionId: roleDefinitions(p.rol).id }
  }
]

// ------------------------------------------------------------------ colas
var enColas Permiso[] = [
  { identidad: apiId, rol: 'Storage Queue Data Message Sender', recurso: datos.colaEntrantes }
  { identidad: apiId, rol: 'Storage Queue Data Reader', recurso: datos.colaEntrantes }
  { identidad: procesadorId, rol: 'Storage Queue Data Contributor', recurso: datos.colaEntrantes } // también la usa KEDA para escalar
  { identidad: procesadorId, rol: 'Storage Queue Data Message Sender', recurso: datos.colaNoProcesados }
]

resource colas 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' existing = [for p in enColas: { parent: cuenta::colas, name: p.recurso }]

resource permisosEnColas 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (p, i) in enColas: {
    name: guid(colas[i].id, p.identidad, p.rol)
    scope: colas[i]
    properties: { principalId: p.identidad, principalType: 'ServicePrincipal', roleDefinitionId: roleDefinitions(p.rol).id }
  }
]

// ------------------------------------------------------------------ operador
resource claveInicial 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = { parent: vault, name: 'supervisor-inicial-clave' }
resource conocimiento 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' existing = {
  parent: cuenta::blobs
  name: datos.contenedorConocimiento
}

resource operadorLeeClaveInicial 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(operadorId)) {
  name: guid(claveInicial.id, operadorId, 'Key Vault Secrets User')
  scope: claveInicial
  properties: { principalId: operadorId, principalType: 'User', roleDefinitionId: roleDefinitions('Key Vault Secrets User').id }
}

resource operadorCargaConocimiento 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(operadorId)) {
  name: guid(conocimiento.id, operadorId, 'Storage Blob Data Contributor')
  scope: conocimiento
  properties: { principalId: operadorId, principalType: 'User', roleDefinitionId: roleDefinitions('Storage Blob Data Contributor').id }
}

resource operadorConsultaIndice 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(operadorId)) {
  name: guid(busqueda.id, operadorId, 'Search Index Data Reader')
  scope: busqueda
  properties: { principalId: operadorId, principalType: 'User', roleDefinitionId: roleDefinitions('Search Index Data Reader').id }
}
