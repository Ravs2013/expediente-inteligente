# Despliegue en Azure

La plataforma se despliega con [Azure Developer CLI](https://aka.ms/azd). Hay dos caminos con el mismo resultado: GitHub Actions, que
construye las imágenes por ti, o tu equipo, que necesita Docker.

## Requisitos

- Una suscripción de Azure con rol de propietario, o de colaborador más administrador de acceso de usuarios.
- Una clave de [Gemini](https://aistudio.google.com/apikey) y otra de [Groq](https://console.groq.com/keys). Con una sola funciona sin
  respaldo: escribe `sin-configurar` en lugar de la otra. La base de conocimiento necesita la de Gemini.
- `azd` 1.24 o posterior y Azure CLI. [Azure Cloud Shell](https://shell.azure.com) trae ambos y sirve para el primer camino, que no usa
  Docker. Actívale el almacenamiento persistente: la carpeta `.azure` del repositorio guarda la configuración del ambiente.

Los comandos se ejecutan en la raíz de un clon del repositorio, después de iniciar sesión. En Cloud Shell la sesión ya está iniciada.

```bash
azd auth login
az login
```

## Con GitHub Actions

```bash
azd env new <ambiente>
azd provision            # crea la plataforma: pide la suscripción, la región y las dos claves
azd pipeline config      # conecta el repositorio de GitHub con Azure
```

`azd pipeline config` crea una identidad administrada con credencial federada (elige *Federated Managed Identity*) y guarda en el
repositorio las variables y los secretos del ambiente. Desde entonces, cada cambio en `main` pasa por el flujo de calidad y se publica solo.

Al terminar, azd ofrece enviar los cambios para iniciar la primera publicación. También se puede iniciar desde la pestaña *Actions*, flujo
*Publicación*.

## Desde tu equipo

```bash
azd env new <ambiente>
azd up                   # plataforma, imágenes y servicios
```

Después de un cambio de código basta con `azd deploy`, o `azd deploy backend` para un solo servicio.

## Primer ingreso

```bash
azd env get-value WEB_URL
az keyvault secret show --vault-name "$(azd env get-value AZURE_KEY_VAULT_NAME)" --name supervisor-inicial-clave --query value --output tsv
```

Entra como `supervisor` con esa contraseña. La web app pide cambiarla y, desde *Cuentas*, permite crear las demás.

Si el despliegue lo hizo GitHub Actions, la dirección aparece en el resumen de la ejecución.

## Configuración

Se definen antes de `azd provision` con `azd env set NOMBRE valor`. Todas son opcionales.

| Variable | Por defecto | Uso |
|---|---|---|
| `ENTORNO` | `dev` | `staging` o `prod`. Producción usa PostgreSQL de uso general, dos réplicas de búsqueda, almacenamiento redundante, 90 días de registros y protección contra purga en Key Vault |
| `POSTGRES_LOCATION` | La región principal | Otra región para PostgreSQL, si la principal no tiene capacidad |
| `SEARCH_LOCATION` | La región principal | Otra región para AI Search |
| `CORREOS_DE_ALERTA` | Vacío | Correos, separados por comas, que reciben las alertas. Sin valor no se crean |

Estas se aplican al publicar los servicios, con `azd deploy`:

| Variable | Por defecto | Uso |
|---|---|---|
| `REPLICAS_MINIMAS` | `0` | Con `1`, la API, el procesador y el gateway quedan siempre encendidos y no hay espera inicial |
| `LECTORES_BI` | Vacío | Cuentas que leen las vistas de [Power BI](../analytics/powerbi/README.md) |
| `BACKEND_AJUSTES` | `{}` | JSON con variables de [`config.py`](../src/backend/app/config.py), por ejemplo `{"MODELO_CHAT": "groq:openai/gpt-oss-120b"}` |

Si cambias una variable después de configurar GitHub, vuelve a ejecutar `azd pipeline config` o actualízala en *Settings, Secrets and
variables*.

## Si algo falla

| Mensaje | Qué hacer |
|---|---|
| `LocationIsOfferRestricted` en PostgreSQL | `azd env set POSTGRES_LOCATION <otra región>` y `azd provision` |
| `RequestDisallowedByAzure` | La suscripción limita las regiones: crea el ambiente en una permitida |
| `InsufficientResourcesAvailable` en AI Search | `azd env set SEARCH_LOCATION <otra región>` y `azd provision` |
| La API no llega a estar lista | `az containerapp logs show` con los nombres de `azd env get-values`; ver [operación](operacion.md#registros) |

`azd provision` y `azd deploy` se pueden repetir: aplican solo las diferencias.

## Eliminar un ambiente

```bash
azd down --purge
```

Borra el grupo de recursos con todos los datos, y purga el Key Vault para que su nombre quede libre. En producción, la protección contra
purga lo conserva durante su periodo de retención.
