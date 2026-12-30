using 'backend.bicep'

param imagen = readEnvironmentVariable('SERVICE_BACKEND_IMAGE_NAME')
param entorno = readEnvironmentVariable('ENTORNO')
param postgresHost = readEnvironmentVariable('POSTGRES_HOST')
param searchEndpoint = readEnvironmentVariable('AZURE_SEARCH_ENDPOINT')
param lectoresBi = readEnvironmentVariable('LECTORES_BI', '')
param replicasMinimas = int(readEnvironmentVariable('REPLICAS_MINIMAS', '0'))
param ajustes = json(readEnvironmentVariable('BACKEND_AJUSTES', '{}'))
