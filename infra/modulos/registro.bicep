// Registro de contenedores. Sin usuario administrador: las identidades descargan las imágenes con AcrPull.

param location string
param tags object
param nombre string

resource registro 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: nombre
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

output servidor string = registro.properties.loginServer
