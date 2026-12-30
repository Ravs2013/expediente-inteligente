# 0007. Las cuentas de la web app viven en PostgreSQL, con sesiones firmadas por la API

**Estado:** aceptada

## Contexto

La web app necesita saber quién hace cada acción y con qué rol. Lo habitual en Azure es delegarlo en Microsoft Entra ID, pero eso exige
registrar una aplicación en el directorio y asignarle usuarios, un permiso que quien despliega la plataforma no siempre tiene.

## Decisión

La plataforma administra sus cuentas:

- tres roles: analista, supervisor y auditor. El auditor solo lee: ve los datos personales enmascarados y no abre los PDF;
- contraseñas de doce caracteres como mínimo, guardadas con Argon2id. Las que asigna un supervisor son temporales y se cambian al entrar;
- sesiones JWT de ocho horas, firmadas con un secreto de Key Vault. Cada token lleva la versión de la cuenta: cambiar la contraseña o
  desactivar la cuenta invalida las sesiones abiertas;
- bloqueo temporal por cuenta y por dirección IP después de varios intentos fallidos;
- la primera cuenta de supervisor se crea al desplegar, con una contraseña de un solo uso guardada en Key Vault.

El rol se lee de la base de datos en cada solicitud, no del token.

## Alternativas

- **Microsoft Entra ID**: es la opción recomendada si la organización administra el directorio, porque agrega inicio de sesión único y
  segundo factor. El cambio se limita a `app/acceso` y a la vista de ingreso: el resto del código solo conoce al usuario y su rol.

## Consecuencias

- La plataforma se despliega sin permisos sobre el directorio.
- No hay segundo factor ni integración con las altas y bajas de la organización: antes de usarla con datos de clientes corresponde migrar a
  la alternativa.
