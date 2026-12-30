using 'gateway.bicep'

param imagen = readEnvironmentVariable('SERVICE_GATEWAY_IMAGE_NAME')
param entorno = readEnvironmentVariable('ENTORNO')
param postgresHost = readEnvironmentVariable('POSTGRES_HOST')
param replicasMinimas = int(readEnvironmentVariable('REPLICAS_MINIMAS', '0'))
