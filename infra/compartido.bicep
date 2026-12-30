// Nombres y constantes que comparten la plataforma (azd provision) y los servicios (azd deploy).
//
// Cada servicio localiza por nombre los recursos de la plataforma, sin pasar sus datos de un despliegue a otro.

@export()
@description('Nombres de los recursos de un ambiente.')
type Nombres = {
  idApi: string
  idProcesador: string
  idGateway: string
  idIngesta: string

  api: string
  procesador: string
  gateway: string
  jobRetencion: string
  jobEvaluacion: string
  jobIngesta: string

  contenedores: string
  registro: string
  secretos: string
  almacenamiento: string
  busqueda: string
  logAnalytics: string
  appInsights: string
}

@export()
@description('Nombres únicos por suscripción y ambiente, y estables entre despliegues.')
func nombresDe(grupoDeRecursosId string) Nombres => {
  idApi: 'id-api-${uniqueString(grupoDeRecursosId)}'
  idProcesador: 'id-procesador-${uniqueString(grupoDeRecursosId)}'
  idGateway: 'id-gateway-${uniqueString(grupoDeRecursosId)}'
  idIngesta: 'id-ingesta-${uniqueString(grupoDeRecursosId)}'

  api: 'ca-api-${uniqueString(grupoDeRecursosId)}'
  procesador: 'ca-procesador-${uniqueString(grupoDeRecursosId)}'
  gateway: 'ca-gateway-${uniqueString(grupoDeRecursosId)}'
  jobRetencion: 'job-retencion-${uniqueString(grupoDeRecursosId)}'
  jobEvaluacion: 'job-evaluacion-${uniqueString(grupoDeRecursosId)}'
  jobIngesta: 'job-ingesta-${uniqueString(grupoDeRecursosId)}'

  contenedores: 'cae-${uniqueString(grupoDeRecursosId)}'
  registro: 'cr${uniqueString(grupoDeRecursosId)}'
  secretos: 'kv-${uniqueString(grupoDeRecursosId)}'
  almacenamiento: 'st${uniqueString(grupoDeRecursosId)}'
  busqueda: 'srch-${uniqueString(grupoDeRecursosId)}'
  logAnalytics: 'log-${uniqueString(grupoDeRecursosId)}'
  appInsights: 'appi-${uniqueString(grupoDeRecursosId)}'
}

@export()
@description('Contenedores, colas, índice y base de datos. Coinciden con los valores por defecto de cada servicio.')
var datos = {
  baseDeDatos: 'expediente'
  contenedorExpedientes: 'expedientes'
  contenedorConocimiento: 'conocimiento'
  colaEntrantes: 'expedientes-entrantes'
  colaNoProcesados: 'expedientes-entrantes-no-procesados'
}
