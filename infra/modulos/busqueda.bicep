// Azure AI Search para la base de conocimiento: búsqueda híbrida con semantic ranker. Sin claves: solo Microsoft Entra ID.
//
// El índice lo crea la ingesta, que también calcula los vectores: el servicio no necesita acceso a ningún modelo.

param location string
param tags object
param nombre string

@description('Dos réplicas o más tienen SLA de lectura.')
param replicas int

@allowed(['free', 'standard'])
@description('Plan del semantic ranker. free: hasta 1000 consultas al mes sin costo.')
param semanticRanker string

resource busqueda 'Microsoft.Search/searchServices@2025-05-01' = {
  name: nombre
  location: location
  tags: tags
  sku: { name: 'basic' } // el nivel gratuito no incluye semantic ranker
  properties: {
    replicaCount: replicas
    partitionCount: 1
    semanticSearch: semanticRanker
    disableLocalAuth: true
  }
}

output endpoint string = 'https://${busqueda.name}.search.windows.net'
