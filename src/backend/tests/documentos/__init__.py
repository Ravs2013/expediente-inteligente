"""Documentos sintéticos para las pruebas, dibujados al momento con personas, entidades y números inventados.

``python -m tests.documentos CARPETA`` los escribe en disco para cargarlos a mano en la web app.
"""

from .casos import CLAVES, Caso, Documento, crear_caso

__all__ = ["CLAVES", "Caso", "Documento", "crear_caso"]
