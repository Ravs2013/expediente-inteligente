"""Pipeline documental de Banca de Consumo.

Lo comparten dos procesos que corren con la misma imagen:

- la API recibe los PDF, crea el expediente, lo encola y muestra su avance;
- el procesador (``python -m app.expedientes.procesador``) toma los expedientes de la cola y ejecuta la clasificación, la
  extracción, la validación y la decisión.

``dominio``, ``valores`` y ``reglas`` no dependen de Azure, de la base de datos ni de los modelos.
"""
