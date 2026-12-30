"""Prompts versionados (YAML y Jinja2, validados con Pydantic) y textos fijos de respuesta."""

from .catalogo import CatalogoPrompts, DefinicionPrompt, ErrorCatalogo, Prompt, PromptRenderizado, cargar_catalogo, catalogo_de

__all__ = ["CatalogoPrompts", "DefinicionPrompt", "ErrorCatalogo", "Prompt", "PromptRenderizado", "cargar_catalogo", "catalogo_de"]
