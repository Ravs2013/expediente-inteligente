"""Acceso a los proveedores de modelos (Gemini y Groq) con errores tipados, reintentos, respaldo y registro.

- ``referencia``: modelos escritos como ``proveedor:modelo``.
- ``errores``: clasificación de los errores de un proveedor.
- ``circuito``: interruptor de circuito por proveedor.
- ``resiliencia``: reintentos, cadena de respaldo y contexto de cada llamada.
- ``registro``: cada intento queda en ``obs.llamadas_modelo``.
- ``chat`` y ``embeddings``: clientes para LangChain y para la búsqueda vectorial.
- ``salida_estructurada``: respuestas validadas con Pydantic.
- ``precios``: costo estimado de un turno.
"""
