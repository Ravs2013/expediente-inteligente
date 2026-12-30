using 'ingesta.bicep'

param imagen = readEnvironmentVariable('SERVICE_INGESTA_IMAGE_NAME')
param searchEndpoint = readEnvironmentVariable('AZURE_SEARCH_ENDPOINT')
