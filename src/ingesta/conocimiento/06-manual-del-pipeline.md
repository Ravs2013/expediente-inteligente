---
tipo: manual
fecha: 2026-12-29
---
# Manual del pipeline documental

## Etapas

1. Recepción: se guarda cada PDF, se calcula su huella y se verifica que no esté dañado, protegido con contraseña, duplicado ni supere las 40 páginas. También se detecta si tiene capa de texto o es un escaneo. Después el expediente entra a la cola.
2. Clasificación: se identifica cada documento (boleta, recibo por honorarios, constancia de deuda, póliza o reclamo). Uno no reconocido pasa a clasificación manual sin detener los demás.
3. Extracción: se leen los campos de cada documento con su evidencia literal, la página y la confianza. Si la evidencia no aparece en el texto del PDF, la confianza baja y el campo pasa a revisión.
4. Validación: se evalúan las reglas del producto y los cruces entre documentos.
5. Decisión: el sistema recomienda un resultado y prepara la comunicación al cliente. La decisión final es del analista.
6. Registro: se guardan los tiempos, las llamadas a los modelos y el ahorro estimado del cliente.

## Estados del expediente

| Estado | Qué significa | Qué hace el analista |
| --- | --- | --- |
| En cola | Espera al procesador | Nada |
| Procesando | El pipeline está trabajando | Puede seguir el avance en vivo |
| Listo para evaluación | Todas las reglas se cumplen | Confirma y envía a evaluación |
| Observado al cliente | Falta información o un documento no cumple | Revisa el mensaje y notifica |
| En revisión | Requiere criterio: alertas o campos con poca confianza | Revisa la excepción y decide |
| Derivado | Reclamo enviado al área especializada | Confirma la derivación |
| Error | El pipeline no pudo terminar | Lee la sugerencia y usa Reintentar |
| Cerrado | Hay una decisión humana registrada | Un supervisor puede reabrirlo |

## Proveedores de IA, reintentos y respaldo

- Gemini es el proveedor principal: lee el PDF completo, incluidos los escaneos.
- Un error pasajero (límite por minuto, error del servidor, tiempo agotado o red) se intenta hasta 3 veces, con esperas crecientes. Si continúa, responde Groq.
- Un error definitivo (clave rechazada, sin permiso, modelo inexistente, cuota agotada o contenido bloqueado) pasa a Groq de inmediato.
- Groq trabaja con el texto del PDF. Para un escaneo necesita un modelo de visión; si no está configurado, el expediente queda en error con la sugerencia correspondiente.
- Tras 5 fallos seguidos, las llamadas van directo al respaldo durante 2 minutos.
- Si ambos proveedores fallan con errores pasajeros, el expediente vuelve a la cola y se reintenta. A la tercera entrega fallida queda en error y el mensaje pasa a la cola de no procesados.

## Correcciones y auditoría

Cada corrección, dato personal consultado, documento abierto y decisión queda registrado con el usuario y la hora. Al corregir un campo se recalculan las reglas y la recomendación.
