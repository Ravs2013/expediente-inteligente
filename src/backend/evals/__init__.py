"""Evaluación del asistente antes de publicar un cambio de modelo, prompt o base de conocimiento.

- ``python -m evals.asistente``: preguntas de referencia y ataques contra una API en marcha, con umbrales de calidad;
- ``python -m evals.recuperacion``: calidad de la búsqueda en la base de conocimiento;
- ``python -m evals.prompts``: exactitud del router con distintas versiones de su prompt.

La calidad en uso real la mide ``app.tareas.evaluacion`` con una muestra de los turnos.
"""
