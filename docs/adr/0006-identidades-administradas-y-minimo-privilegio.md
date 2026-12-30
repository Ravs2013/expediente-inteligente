# 0006. Cada componente tiene su propia identidad, sin contraseñas y con los permisos mínimos

**Estado:** aceptada

## Contexto

Los servicios necesitan leer documentos, colas, secretos y la base de datos. Una cadena de conexión compartida simplifica el inicio, pero se
filtra con facilidad, es difícil de rotar y da a cada componente el acceso de todos.

## Decisión

- La API, el procesador, el gateway y la ingesta tienen una identidad administrada cada uno.
- Storage, AI Search y PostgreSQL solo aceptan Microsoft Entra ID: las claves de cuenta y las contraseñas de base de datos están
  desactivadas.
- Los permisos se asignan sobre cada secreto, contenedor o cola, no sobre el grupo de recursos. `infra/modulos/permisos.bicep` los reúne en
  un solo lugar.
- En PostgreSQL, la API administra el esquema y crea los roles de las demás identidades. El procesador escribe expedientes, el gateway lee
  las vistas `mcp` y las cuentas de Power BI leen las vistas `bi`. Las pruebas de integración verifican qué puede y qué no puede hacer cada
  rol.
- Los secretos inevitables (claves de los proveedores de IA, firma de sesiones, clave del gateway) están en Key Vault. azd genera los
  propios una vez y ninguno pasa por el repositorio.
- GitHub Actions entra a Azure con una credencial federada, sin secretos de larga duración.

## Consecuencias

- Comprometer un componente expone solo lo que ese componente usa: el gateway, por ejemplo, no puede leer un PDF ni un DNI.
- En un ambiente nuevo, los demás servicios esperan a que la API cree sus roles. El arranque lo contempla con reintentos.
- En el desarrollo local, los servicios usan contraseñas de PostgreSQL y Azurite que no existen fuera de `compose.yaml`.
