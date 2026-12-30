// Key Vault con control de acceso por roles. Container Apps lee cada secreto por referencia, con la identidad del servicio:
// ningún valor queda en la configuración de los contenedores ni en el repositorio.

param location string
param tags object
param nombre string
param proteccionContraPurga bool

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

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: nombre
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 30
    enablePurgeProtection: proteccionContraPurga ? true : null // una vez activada no se puede quitar
    publicNetworkAccess: 'Enabled'
  }
}

var secretos = [
  { nombre: 'jwt-signing-key', valor: jwtSigningKey }
  { nombre: 'sal-seudonimos', valor: salSeudonimos }
  { nombre: 'gateway-api-key', valor: gatewayApiKey }
  { nombre: 'supervisor-inicial-clave', valor: supervisorInicialClave }
  { nombre: 'gemini-api-key', valor: geminiApiKey }
  { nombre: 'groq-api-key', valor: groqApiKey }
]

resource secreto 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [
  for s in secretos: {
    parent: vault
    name: s.nombre
    properties: { value: s.valor, contentType: 'text/plain' }
  }
]
