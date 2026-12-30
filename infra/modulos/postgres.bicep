// PostgreSQL Flexible Server con autenticación de Microsoft Entra ID: no existe ninguna contraseña de base de datos.
//
// La identidad de la API administra el servidor: aplica las migraciones y crea los roles de mínimo privilegio de las demás
// identidades (src/backend/app/db/roles.py).

import { datos } from '../compartido.bicep'

param location string
param tags object
param nombre string
param sku { name: string, tier: 'Burstable' | 'GeneralPurpose' }
param diasDeRespaldo int
param administrador { nombre: string, principalId: string }

resource servidor 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: nombre
  location: location
  tags: tags
  sku: sku
  properties: {
    version: '16'
    storage: { storageSizeGB: 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: diasDeRespaldo, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Disabled'
      tenantId: tenant().tenantId
    }
    network: { publicNetworkAccess: 'Enabled' }
  }

  resource base 'databases' = {
    name: datos.baseDeDatos
    properties: { charset: 'UTF8', collation: 'en_US.utf8' }
  }

  // Regla «Permitir servicios de Azure»: Container Apps en el plan de consumo no tiene una IP de salida fija.
  resource serviciosDeAzure 'firewallRules' = {
    name: 'servicios-de-azure'
    properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
  }

  resource admin 'administrators' = {
    name: administrador.principalId
    dependsOn: [base, serviciosDeAzure] // el servidor no admite cambios en paralelo
    properties: {
      principalType: 'ServicePrincipal'
      principalName: administrador.nombre
      tenantId: tenant().tenantId
    }
  }
}

output host string = servidor.properties.fullyQualifiedDomainName
