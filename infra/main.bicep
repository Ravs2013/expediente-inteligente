// Expediente Inteligente: plataforma de un ambiente (azd provision).
//
// Crea el grupo de recursos y lo que comparten los servicios: identidades, secretos, datos, registro de contenedores, ambiente
// de Container Apps y monitoreo. Después, cada servicio se despliega con su propia plantilla e imagen (azd deploy):
// gateway.bicep, backend.bicep e ingesta.bicep.
targetScope = 'subscription'

@minLength(1)
@maxLength(32)
@description('Nombre del ambiente de azd. El grupo de recursos se llama rg-<ambiente>.')
param environmentName string

@description('Región principal.')
@metadata({ azd: { type: 'location' } })
param location string

@description('Región de PostgreSQL. Vacío: la principal. Algunas suscripciones no tienen capacidad en todas las regiones.')
param postgresLocation string = ''

@description('Región de Azure AI Search. Vacío: la principal.')
param searchLocation string = ''

@allowed(['dev', 'staging', 'prod'])
@description('Define tamaños, redundancia y retención.')
param entorno string = 'dev'

@description('Correos que reciben las alertas, separados por comas. Vacío: no se crean alertas.')
param correosDeAlerta string = ''

@description('Identidad que aprovisiona. azd completa ambos valores.')
param principalId string = ''
param principalType string = 'User'

// ------------------------------------------------------------------ claves de los proveedores de IA (azd las pide una vez)
@secure()
@description('Clave de Google AI Studio (aistudio.google.com/apikey). Escribe sin-configurar para no usar Gemini.')
param geminiApiKey string

@secure()
@description('Clave de Groq (console.groq.com/keys). Escribe sin-configurar para no usar Groq.')
param groqApiKey string

// ------------------------------------------------------------------ secretos propios (azd los genera una vez y los conserva)
@secure()
@description('Firma las sesiones de la web app.')
@metadata({ azd: { type: 'generate', config: { length: 64, noSpecial: true } } })
param jwtSigningKey string

@secure()
@description('Sal de los seudónimos de usuario. Si cambia, los registros anteriores ya no se pueden relacionar con los nuevos.')
@metadata({ azd: { type: 'generate', config: { length: 48, noSpecial: true } } })
param salSeudonimos string

@secure()
@description('Clave con la que la API llama al gateway MCP.')
@metadata({ azd: { type: 'generate', config: { length: 48, noSpecial: true } } })
param gatewayApiKey string

@secure()
@description('Contraseña de un solo uso de la primera cuenta de supervisor.')
@metadata({ azd: { type: 'generate', config: { length: 20, noSpecial: true } } })
param supervisorInicialClave string

var tags = {
  'azd-env-name': environmentName
  aplicacion: 'expediente-inteligente'
  entorno: entorno
}

resource grupo 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module plataforma 'plataforma.bicep' = {
  scope: grupo
  params: {
    location: location
    postgresLocation: empty(postgresLocation) ? location : postgresLocation
    searchLocation: empty(searchLocation) ? location : searchLocation
    tags: tags
    entorno: entorno
    operadorId: principalType == 'User' ? principalId : ''
    jwtSigningKey: jwtSigningKey
    salSeudonimos: salSeudonimos
    gatewayApiKey: gatewayApiKey
    supervisorInicialClave: supervisorInicialClave
    geminiApiKey: geminiApiKey
    groqApiKey: groqApiKey
    correosDeAlerta: empty(correosDeAlerta) ? [] : split(correosDeAlerta, ',')
  }
}

// azd guarda estas salidas en el ambiente: las leen azd deploy, las plantillas de los servicios y la documentación.
output AZURE_LOCATION string = location
output AZURE_RESOURCE_GROUP string = grupo.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = plataforma.outputs.registroServidor
output AZURE_KEY_VAULT_NAME string = plataforma.outputs.secretosNombre
output AZURE_STORAGE_ACCOUNT_NAME string = plataforma.outputs.almacenamientoNombre
output AZURE_SEARCH_ENDPOINT string = plataforma.outputs.searchEndpoint
output POSTGRES_HOST string = plataforma.outputs.postgresHost
output ENTORNO string = entorno
