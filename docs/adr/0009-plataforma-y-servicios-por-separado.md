# 0009. La plataforma y cada servicio se despliegan por separado

**Estado:** aceptada

## Contexto

Con toda la infraestructura en una plantilla, crear un Container App exige una imagen que todavía no existe. Las salidas habituales son una
imagen provisional, un script que decide si el recurso ya existe o un segundo despliegue imperativo. Las tres dejan el estado real fuera de
la plantilla.

## Decisión

La infraestructura se divide en dos niveles, ambos en Bicep y coordinados por Azure Developer CLI:

- **Plataforma** (`infra/main.bicep`, con `azd provision`): lo que comparten los servicios. Identidades, permisos, secretos, almacenamiento,
  base de datos, búsqueda, registro de imágenes, ambiente de Container Apps y monitoreo.
- **Servicios** (`infra/gateway.bicep`, `backend.bicep` e `ingesta.bicep`, con `azd deploy`): cada uno recibe la imagen recién publicada y
  declara su contenedor completo, con variables, secretos, sondas y escalado.

Los servicios encuentran la plataforma por nombre (`infra/compartido.bicep`), sin pasar valores de un despliegue a otro.

La API, el procesador y las tareas programadas comparten imagen y plantilla. Son procesos de un mismo código y una misma base de datos: se
publican juntos para que nunca convivan versiones distintas.

## Consecuencias

- No hay imágenes provisionales ni scripts de despliegue: GitHub Actions ejecuta los mismos dos comandos que una persona.
- Publicar un cambio de código no toca la plataforma, y agregar un servicio es agregar una carpeta, una plantilla y una entrada en
  `azure.yaml`.
- Las migraciones las aplica la API al arrancar, antes de recibir tráfico. Deben ser compatibles con la versión anterior, que sigue
  atendiendo durante el cambio.
