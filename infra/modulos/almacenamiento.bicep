// Blob Storage y Storage Queues. Solo aceptan Microsoft Entra ID: la cuenta no tiene claves habilitadas.

import { datos } from '../compartido.bicep'

param location string
param tags object
param nombre string
param sku string

resource cuenta 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: nombre
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: sku }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }

  resource blobs 'blobServices' = {
    name: 'default'
    properties: {
      deleteRetentionPolicy: { enabled: true, days: 14 }
      containerDeleteRetentionPolicy: { enabled: true, days: 14 }
    }

    resource contenedores 'containers' = [
      for contenedor in [datos.contenedorExpedientes, datos.contenedorConocimiento]: {
        name: contenedor
        properties: { publicAccess: 'None' }
      }
    ]
  }

  resource colas 'queueServices' = {
    name: 'default'

    resource elementos 'queues' = [
      for cola in [datos.colaEntrantes, datos.colaNoProcesados]: {
        name: cola
      }
    ]
  }
}
