-- Dos expedientes con datos inventados: uno listo y cerrado, y uno observado con el SLA por vencer.
INSERT INTO exp.catalogo_procesos (clave, nombre, equipo, sla_horas, minutos_referencia, descripcion, orden) VALUES
    ('compra_deuda', 'Compra de deuda', 'Back office créditos', 96, 50, '-', 1),
    ('reclamo', 'Reclamo', 'Reclamos', NULL, 40, '-', 2);

INSERT INTO exp.expedientes (id, proceso, canal, region, estado, etapa_actual, cliente, dni, solicitud, resultado, decision, asignado_a, creado_por,
                             sla_vence, intentos, minutos_revision, creado_en, procesado_en, cerrado_en) VALUES
    ('EXP-2026-000001', 'compra_deuda', 'Banca Móvil', 'Lima', 'cerrado', 'registro', 'María Quispe', '46218739', '{"monto": 18500}', 'Directo',
     '{"titulo": "Listo para evaluación"}', 'Ana Analista', 'Ana Analista', now() + interval '3 days', 1, 4,
     now() - interval '2 hours', now() - interval '119 minutes', now() - interval '1 hour'),
    ('EXP-2026-000002', 'reclamo', 'Agencia', 'Cusco', 'observado', 'registro', 'Ana Torres', '72459183', '{}', 'Observado al cliente',
     '{"titulo": "Observado: falta sustento", "motivo": "Falta sustento"}', 'Ana Analista', 'Ana Analista', now() + interval '5 hours', 2, 0,
     now() - interval '1 hour', now() - interval '58 minutes', NULL);

INSERT INTO exp.reglas (expediente_id, grupo, regla, nombre, estado, detalle, norma) VALUES
    ('EXP-2026-000002', 'Reclamo', 'sustento', 'Sustento del reclamo', 'falla', 'Escribir a ana.torres@example.com o al 999 000 111', 'Política interna'),
    ('EXP-2026-000002', 'Reclamo', 'titular', 'Titular del reclamo', 'ok', 'Ana Torres coincide con el solicitante', NULL);

INSERT INTO exp.eventos (expediente_id, etapa, estado, mensaje, detalle, duracion_ms, actor) VALUES
    ('EXP-2026-000002', 'recepcion', 'ok', '«reclamo de ana.pdf» verificado', NULL, NULL, 'api'),
    ('EXP-2026-000002', 'extraccion', 'alerta', 'Reclamo: 9 de 10 campos.', '{"proveedor": "groq"}', 1800, 'procesador');

INSERT INTO exp.etapas (expediente_id, etapa, estado, fin, duracion_ms, proveedor, respaldo) VALUES
    ('EXP-2026-000001', 'extraccion', 'ok', now(), 1200, 'gemini', FALSE),
    ('EXP-2026-000002', 'extraccion', 'alerta', now(), 1800, 'groq', TRUE);

INSERT INTO obs.llamadas_modelo (ts, servicio, origen, operacion, proveedor, modelo, intento, resultado, tipo_error, duracion_ms) VALUES
    (now(), 'procesador', 'pipeline', 'extraccion', 'gemini', 'modelo', 1, 'error', 'servidor', 300),
    (now(), 'procesador', 'pipeline', 'extraccion', 'groq', 'modelo', 1, 'ok', NULL, 900);
