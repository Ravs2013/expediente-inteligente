"""Clasificación y extracción de documentos con Gemini (principal) y Groq (respaldo).

- ``motor``: arma la cadena de proveedores para cada documento e interpreta sus respuestas.
- ``clientes``: solicitudes HTTP a cada proveedor.
- ``esquemas``: contrato JSON que debe cumplir la respuesta.
- ``evidencia``: comprueba que lo que el modelo cita exista en el PDF.
"""

from .motor import Lectura, MotorExtraccion

__all__ = ["Lectura", "MotorExtraccion"]
