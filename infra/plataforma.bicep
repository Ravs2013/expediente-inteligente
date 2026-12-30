// Recursos que comparten los servicios de un ambiente. main.bicep crea el grupo y delega aquí.

import { nombresDe } from 'compartido.bicep'

param location string
param postgresLocation string
param searchLocation string
param tags object

@allowed(['dev', 'staging', 'prod'])
param entorno string

@description('Object ID de la persona que aprovisiona. Vacío cuando lo hace un proceso automático.')
param operadorId string

@secure()
param jwtSigningKey string
@secure()
param salSeudonimos string
@secure()
param gatewayApiKey string
@secure()
param supervisorInicialClave string
@secure()
param geminiApiKey string
@secure()
param groqApiKey string

param correosDeAlerta string[]

var n = nombresDe(resourceGroup().id)

// Tamaños por entorno. Los dos primeros comparten el menor costo posible.
var minimo = {
  postgres: { name: 'Standard_B1ms', tier: 'Burstable' }
  diasDeRespaldo: 7
  almacenamiento: 'Standard_LRS'
  replicasDeBusqueda: 1
  semanticRanker: 'free'
  diasDeRegistros: 30
}
var tamanos = {
  dev: minimo
  staging: minimo
  prod: {
    postgres: { name: 'Standard_D2ds_v5', tier: 'GeneralPurpose' }
    diasDeRespaldo: 35
    almacenamiento: 'Standard_ZRS'
    replicasDeBusqueda: 2
    semanticRanker: 'standard'
    diasDeRegistros: 90
  }
}[entorno]

module identidades 'modulos/identidades.bicep' = {
  params: {
    location: location
    tags: tags
    nombres: [n.idApi, n.idProcesador, n.idGateway, n.idIngesta]
  }
}

module monitoreo 'modulos/monitoreo.bicep' = {
  params: {
    location: location
    tags: tags
    nombreLogAnalytics: n.logAnalytics
    nombreAppInsights: n.appInsights
    diasDeRetencion: tamanos.diasDeRegistros
  }
}

module secretos 'modulos/secretos.bicep' = {
  params: {
    location: location
    tags: tags
    nombre: n.secretos
    proteccionContraPurga: entorno == 'prod'
    jwtSigningKey: jwtSigningKey
    salSeudonimos: salSeudonimos
    gatewayApiKey: gatewayApiKey
    supervisorInicialClave: supervisorInicialClave
    geminiApiKey: geminiApiKey
    groqApiKey: groqApiKey
  }
}

module registro 'modulos/registro.bicep' = {
  params: { location: location, tags: tags, nombre: n.registro }
}

module almacenamiento 'modulos/almacenamiento.bicep' = {
  params: { location: location, tags: tags, nombre: n.almacenamiento, sku: tamanos.almacenamiento }
}

module busqueda 'modulos/busqueda.bicep' = {
  params: {
    location: searchLocation
    tags: tags
    nombre: n.busqueda
    replicas: tamanos.replicasDeBusqueda
    semanticRanker: tamanos.semanticRanker
  }
}

module postgres 'modulos/postgres.bicep' = {
  params: {
    location: postgresLocation
    tags: tags
    // La región es parte del nombre: si no tiene capacidad se elige otra sin chocar con el servidor que no se llegó a crear.
    nombre: 'psql-${uniqueString(resourceGroup().id, postgresLocation)}'
    sku: tamanos.postgres
    diasDeRespaldo: tamanos.diasDeRespaldo
    administrador: { nombre: n.idApi, principalId: identidades.outputs.principalIds[0] }
  }
}

module contenedores 'modulos/contenedores.bicep' = {
  params: {
    location: location
    tags: tags
    nombre: n.contenedores
    logAnalyticsNombre: monitoreo.outputs.logAnalyticsNombre
  }
}

module permisos 'modulos/permisos.bicep' = {
  dependsOn: [registro, secretos, almacenamiento, busqueda]
  params: {
    apiId: identidades.outputs.principalIds[0]
    procesadorId: identidades.outputs.principalIds[1]
    gatewayId: identidades.outputs.principalIds[2]
    ingestaId: identidades.outputs.principalIds[3]
    operadorId: operadorId
  }
}

module tablero 'modulos/tablero.bicep' = {
  params: { location: location, tags: tags, appInsightsId: monitoreo.outputs.appInsightsId }
}

module alertas 'modulos/alertas.bicep' = if (!empty(correosDeAlerta)) {
  params: { location: location, tags: tags, appInsightsId: monitoreo.outputs.appInsightsId, correos: correosDeAlerta }
}

output registroServidor string = registro.outputs.servidor
output postgresHost string = postgres.outputs.host
output searchEndpoint string = busqueda.outputs.endpoint
output secretosNombre string = n.secretos
output almacenamientoNombre string = n.almacenamiento
