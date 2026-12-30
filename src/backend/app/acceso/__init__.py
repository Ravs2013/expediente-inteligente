"""Cuentas de usuario, sesiones y roles.

- ``modelos``: roles y usuario autenticado que viaja por la API, el grafo del asistente y el gateway MCP.
- ``claves``: contraseñas con Argon2id.
- ``sesiones``: emisión y verificación de los JWT de sesión.
- ``repositorio``: cuentas en PostgreSQL (esquema ``acceso``).
- ``servicio``: inicio de sesión, cambio de contraseña y administración de cuentas.
"""
