// Una identidad administrada por componente: permisos mínimos y una auditoría que distingue quién hizo cada acción.

param location string
param tags object
param nombres string[]

resource identidades 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = [
  for nombre in nombres: {
    name: nombre
    location: location
    tags: tags
  }
]

@description('Object IDs, en el mismo orden que los nombres recibidos.')
output principalIds string[] = [for i in range(0, length(nombres)): identidades[i].properties.principalId]
