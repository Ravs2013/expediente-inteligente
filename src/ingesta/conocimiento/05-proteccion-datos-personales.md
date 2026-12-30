---
tipo: normativa
fecha: 2026-12-29
fuente: https://www.gob.pe/institucion/anpd/normas-legales/6554453-16-2024-jus
---
# Protección de datos personales en el back office

Resumen de normativa pública y de los controles de la plataforma. Prevalece el texto oficial vigente.

## Marco normativo

- La Ley N.° 29733 desarrolla el derecho fundamental a la protección de los datos personales.
- El Decreto Supremo N.° 016-2024-JUS, publicado el 30 de noviembre de 2024, aprobó su Reglamento vigente, que rige desde fines de marzo de 2025 y reemplazó al de 2013.
- Entre otras novedades, el Reglamento incorpora los principios de transparencia y responsabilidad proactiva, y obliga a notificar los incidentes de seguridad que correspondan a la Autoridad Nacional de Protección de Datos Personales dentro de las 48 horas.

Fuente oficial: Autoridad Nacional de Protección de Datos Personales (gob.pe/anpd) y Diario Oficial El Peruano.

## Controles de la plataforma

- Minimización: el asistente consulta vistas sin DNI, cuentas, tarjetas ni contactos. El cliente aparece con iniciales.
- Enmascarado: la web app muestra enmascarados el DNI, el CCI y los contactos. Ver el dato completo es una acción explícita que queda en la auditoría del expediente.
- Roles: el auditor tiene acceso de solo lectura y no ve datos personales completos ni documentos originales.
- Conversaciones: las preguntas y respuestas se guardan con los datos personales enmascarados y se eliminan al vencer el plazo de retención.
- Proveedores de IA: los documentos se envían solo para clasificarlos y extraer sus campos. Antes de usar datos de clientes se necesita un acuerdo de tratamiento de datos con cada proveedor.
