-- Vistas de lectura. Se recrean completas cuando cambia este archivo; los permisos los aplica app/db/roles.py al arrancar.
--   bi    modelo para Power BI, con nombres de negocio en español
--   mcp   datos minimizados para el gateway MCP: sin DNI, cuentas ni contactos, y con las iniciales del cliente en lugar de su nombre

DROP SCHEMA IF EXISTS mcp CASCADE;
DROP SCHEMA IF EXISTS bi CASCADE;
CREATE SCHEMA bi;
CREATE SCHEMA mcp;

-- =================================================================== bi
CREATE VIEW bi.procesos AS
SELECT nombre             AS "Proceso",
       orden              AS "Orden del proceso",
       equipo             AS "Equipo",
       sla_horas          AS "SLA (h)",
       minutos_referencia AS "Minutos de referencia"
FROM exp.catalogo_procesos;

CREATE VIEW bi.expedientes AS
SELECT e.id                                                        AS "ID expediente",
       (e.creado_en AT TIME ZONE 'America/Lima')::date             AS "Fecha",
       p.nombre                                                    AS "Proceso",
       e.canal                                                     AS "Canal",
       e.region                                                    AS "Región",
       COALESCE(e.tipo_ingreso, 'No aplica')                       AS "Tipo de ingreso",
       CASE e.estado
           WHEN 'recibido' THEN 'En cola'
           WHEN 'procesando' THEN 'Procesando'
           WHEN 'listo' THEN 'Listo para evaluación'
           WHEN 'observado' THEN 'Observado al cliente'
           WHEN 'en_revision' THEN 'En revisión'
           WHEN 'derivado' THEN 'Derivado'
           WHEN 'cerrado' THEN 'Cerrado'
           ELSE 'Error'
       END                                                         AS "Estado",
       COALESCE(e.resultado, CASE WHEN e.estado = 'error' THEN 'Error' ELSE 'En proceso' END) AS "Resultado",
       e.decision ->> 'motivo'                                     AS "Motivo de excepción",
       e.minutos_revision::float8                                  AS "Minutos de revisión",
       EXTRACT(EPOCH FROM e.procesado_en - e.creado_en)::float8    AS "Segundos de pipeline",
       (EXTRACT(EPOCH FROM COALESCE(e.cerrado_en, now()) - e.creado_en) / 3600.0)::float8 AS "Horas de ciclo",
       e.cerrado_en IS NOT NULL                                    AS "Cerrado",
       COALESCE(e.cerrado_en, now()) <= e.sla_vence                AS "Dentro de SLA",
       (e.intentos > 1 OR EXISTS (
           SELECT 1 FROM exp.campos c WHERE c.expediente_id = e.id AND c.corregido_en IS NOT NULL
       ))                                                          AS "Re-trabajo",
       COALESCE(e.decidido_por, e.asignado_a, 'Sin asignar')       AS "Analista",
       NULLIF(e.solicitud ->> 'monto', '')::float8                 AS "Monto (S/)",
       e.ahorro_mensual::float8                                    AS "Ahorro mensual del cliente (S/)",
       (SELECT count(*)::int FROM exp.documentos d WHERE d.expediente_id = e.id) AS "Documentos"
FROM exp.expedientes e
JOIN exp.catalogo_procesos p ON p.clave = e.proceso;

CREATE VIEW bi.documentos AS
SELECT d.id                                                        AS "ID documento",
       d.expediente_id                                             AS "ID expediente",
       COALESCE(t.nombre_tipo, 'No reconocido')                    AS "Tipo de documento",
       CASE
           WHEN d.estado = 'invalido' THEN 'No procesable'
           WHEN d.tiene_texto THEN 'PDF con texto'
           ELSE 'PDF escaneado'
       END                                                         AS "Formato",
       COALESCE(d.paginas, 0)                                      AS "Páginas",
       COALESCE(k.extraidos, 0)                                    AS "Campos extraídos",
       COALESCE(k.corregidos, 0)                                   AS "Campos corregidos",
       COALESCE(k.confianza, d.confianza_clasificacion)::float8    AS "Confianza",
       (COALESCE(k.bajos, 0) > 0 OR COALESCE(k.corregidos, 0) > 0) AS "Requiere revisión",
       d.tipo_corregido                                            AS "Tipo corregido",
       (d.duracion_ms / 1000.0)::float8                            AS "Segundos de extracción",
       COALESCE(initcap(d.proveedor), 'Ninguno')                   AS "Proveedor",
       COALESCE(d.respaldo, FALSE)                                 AS "Respaldo"
FROM exp.documentos d
LEFT JOIN (SELECT DISTINCT tipo, nombre_tipo FROM exp.catalogo_campos) t ON t.tipo = d.tipo
LEFT JOIN LATERAL (
    SELECT count(*) FILTER (WHERE c.valor <> 'null'::jsonb)::int  AS extraidos,
           count(*) FILTER (WHERE c.corregido_en IS NOT NULL)::int AS corregidos,
           avg(c.confianza) FILTER (WHERE c.valor <> 'null'::jsonb) AS confianza,
           count(*) FILTER (WHERE c.confianza < 0.9 AND c.corregido_en IS NULL)::int AS bajos
    FROM exp.campos c
    WHERE c.documento_id = d.id
) k ON TRUE;

CREATE VIEW bi.campos AS
SELECT c.documento_id                                              AS "ID documento",
       cc.etiqueta                                                 AS "Campo",
       cc.etiqueta || ' (' || lower(cc.nombre_tipo) || ')'         AS "Campo y documento",
       c.confianza::float8                                         AS "Confianza del campo",
       c.corregido_en IS NOT NULL                                  AS "Corregido"
FROM exp.campos c
JOIN exp.documentos d ON d.id = c.documento_id
JOIN exp.catalogo_campos cc ON cc.tipo = d.tipo AND cc.clave = c.clave
WHERE c.valor <> 'null'::jsonb OR c.corregido_en IS NOT NULL;

CREATE VIEW bi.etapas AS
SELECT t.id                                                        AS "ID etapa",
       t.expediente_id                                             AS "ID expediente",
       (t.inicio AT TIME ZONE 'America/Lima')::date                AS "Fecha",
       CASE t.etapa
           WHEN 'recepcion' THEN 'Recepción'
           WHEN 'clasificacion' THEN 'Clasificación'
           WHEN 'extraccion' THEN 'Extracción'
           WHEN 'validacion' THEN 'Validación'
           WHEN 'decision' THEN 'Decisión'
           ELSE 'Registro'
       END                                                         AS "Etapa",
       array_position(ARRAY['recepcion', 'clasificacion', 'extraccion', 'validacion', 'decision', 'registro'], t.etapa) AS "Orden de la etapa",
       CASE t.estado WHEN 'ok' THEN 'Correcta' WHEN 'alerta' THEN 'Con observaciones' WHEN 'error' THEN 'Con error' ELSE 'En curso' END AS "Estado",
       (t.duracion_ms / 1000.0)::float8                            AS "Duración (s)",
       t.intento                                                   AS "Intento",
       COALESCE(initcap(t.proveedor), 'No aplica')                 AS "Proveedor",
       t.respaldo                                                  AS "Respaldo",
       COALESCE(replace(t.tipo_error, '_', ' '), 'ninguno')        AS "Tipo de error"
FROM exp.etapas t;

CREATE VIEW bi.llamadas_modelo AS
SELECT l.id                                                        AS "ID llamada",
       (l.ts AT TIME ZONE 'America/Lima')::date                    AS "Fecha",
       EXTRACT(HOUR FROM l.ts AT TIME ZONE 'America/Lima')::int    AS "Hora",
       CASE l.origen WHEN 'chat' THEN 'Asistente IA' WHEN 'pipeline' THEN 'Pipeline documental' ELSE 'Evaluación' END AS "Origen",
       COALESCE(replace(l.operacion, '_', ' '), 'otra')            AS "Operación",
       initcap(l.proveedor)                                        AS "Proveedor",
       l.modelo                                                    AS "Modelo",
       l.intento                                                   AS "Intento",
       CASE l.resultado WHEN 'ok' THEN 'Correcta' WHEN 'error' THEN 'Con error' ELSE 'Omitida' END AS "Resultado",
       COALESCE(replace(l.tipo_error, '_', ' '), 'ninguno')        AS "Tipo de error",
       l.estado_http                                               AS "Estado HTTP",
       l.duracion_ms                                               AS "Duración (ms)",
       l.espera_ms                                                 AS "Espera (ms)",
       COALESCE(l.tokens_entrada, 0)                               AS "Tokens de entrada",
       COALESCE(l.tokens_salida, 0)                                AS "Tokens de salida"
FROM obs.llamadas_modelo l;

CREATE VIEW bi.turnos AS
SELECT t.turno_id                                                  AS "ID turno",
       (t.creado_en AT TIME ZONE 'America/Lima')::date             AS "Fecha",
       EXTRACT(HOUR FROM t.creado_en AT TIME ZONE 'America/Lima')::int AS "Hora",
       initcap(t.rol)                                              AS "Rol",
       CASE
           WHEN t.bloqueado THEN 'Bloqueada'
           WHEN t.intencion = 'mixto' THEN 'Mixta'
           WHEN t.intencion = 'fuera_de_alcance' THEN 'Fuera de alcance'
           ELSE initcap(COALESCE(t.intencion, 'sin clasificar'))
       END                                                         AS "Intención",
       t.latencia_ms                                               AS "Latencia (ms)",
       t.tokens_entrada                                            AS "Tokens de entrada",
       t.tokens_salida                                             AS "Tokens de salida",
       t.costo_usd::float8                                         AS "Costo (USD)",
       t.citas                                                     AS "Citas",
       t.bloqueado                                                 AS "Bloqueado",
       replace(t.motivo_bloqueo, '_', ' ')                         AS "Motivo de bloqueo",
       (t.evaluacion ->> 'groundedness')::float8                   AS "Fundamentación",
       (t.evaluacion ->> 'relevance')::float8                      AS "Relevancia",
       (t.evaluacion ->> 'grounded')::boolean                      AS "Fundamentada",
       COALESCE(initcap(l.proveedor), 'Ninguno')                   AS "Proveedor",
       COALESCE(l.respaldo, FALSE)                                 AS "Respaldo"
FROM asistente.turnos t
LEFT JOIN LATERAL (
    -- Proveedor que redactó la respuesta. Hubo respaldo si otro proveedor falló en la misma operación.
    SELECT s.proveedor,
           EXISTS (
               SELECT 1 FROM obs.llamadas_modelo f
               WHERE f.turno_id = s.turno_id AND f.operacion = s.operacion AND f.proveedor <> s.proveedor AND f.resultado <> 'ok'
           ) AS respaldo
    FROM obs.llamadas_modelo s
    WHERE s.turno_id = t.turno_id AND s.resultado = 'ok' AND s.operacion IN ('synthesize', 'direct_reply')
    ORDER BY s.id DESC
    LIMIT 1
) l ON TRUE;

CREATE VIEW bi.herramientas AS
SELECT t.turno_id                                                  AS "ID turno",
       x.orden::int                                                AS "Orden",
       COALESCE(x.valor ->> 'tool', 'desconocida')                 AS "Herramienta",
       CASE WHEN x.valor ->> 'status' = 'error' THEN 'Con error' ELSE 'Correcta' END AS "Estado",
       COALESCE(replace(x.valor ->> 'error_type', '_', ' '), 'ninguno') AS "Tipo de error"
FROM asistente.turnos t
CROSS JOIN LATERAL jsonb_array_elements(t.herramientas) WITH ORDINALITY AS x (valor, orden);

CREATE VIEW bi.valoraciones AS
SELECT v.turno_id                                                  AS "ID turno",
       v.valor::int                                                AS "Valor",
       COALESCE(v.comentario, '') <> ''                            AS "Con comentario"
FROM asistente.valoraciones v;

CREATE VIEW bi.calendario AS
WITH limites AS (
    SELECT LEAST(
               (SELECT min(creado_en) FROM exp.expedientes),
               (SELECT min(creado_en) FROM asistente.turnos),
               now() - interval '30 days'
           ) AT TIME ZONE 'America/Lima' AS inicio,
           now() AT TIME ZONE 'America/Lima' AS fin
)
SELECT d::date                                                     AS "Fecha",
       EXTRACT(YEAR FROM d)::int                                   AS "Año",
       (EXTRACT(YEAR FROM d) * 100 + EXTRACT(MONTH FROM d))::int   AS "Clave del mes",
       (ARRAY['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Set', 'Oct', 'Nov', 'Dic'])[EXTRACT(MONTH FROM d)::int]
           || ' ' || EXTRACT(YEAR FROM d)::int                     AS "Mes",
       date_trunc('week', d)::date                                 AS "Semana",
       EXTRACT(ISODOW FROM d)::int                                 AS "Orden del día",
       (ARRAY['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'])[EXTRACT(ISODOW FROM d)::int] AS "Día"
FROM limites, generate_series(date_trunc('week', limites.inicio), limites.fin, interval '1 day') AS d;

-- =================================================================== mcp
CREATE VIEW mcp.expedientes AS
SELECT e.id,
       e.proceso,
       p.nombre                                                    AS proceso_nombre,
       e.canal,
       e.region,
       e.estado,
       e.etapa_actual,
       e.resultado,
       e.decision ->> 'titulo'                                     AS recomendacion,
       e.decision ->> 'motivo'                                     AS motivo,
       e.decision_final,
       regexp_replace(COALESCE(e.cliente, ''), '(\S)\S*', '\1.', 'g') AS cliente_iniciales,
       NULLIF(e.solicitud ->> 'monto', '')::numeric                AS monto,
       e.asignado_a,
       e.creado_en,
       e.procesado_en,
       e.cerrado_en,
       e.sla_vence,
       e.cerrado_en IS NULL AND e.sla_vence < now() + interval '24 hours' AS sla_en_riesgo,
       e.error ->> 'tipo'                                          AS tipo_error,
       e.intentos,
       (SELECT count(*) FROM exp.documentos d WHERE d.expediente_id = e.id) AS documentos,
       (SELECT count(*) FROM exp.reglas r WHERE r.expediente_id = e.id AND r.estado = 'falla') AS reglas_fallidas,
       (SELECT count(*) FROM exp.reglas r WHERE r.expediente_id = e.id AND r.estado = 'alerta') AS reglas_alerta,
       (SELECT string_agg(DISTINCT COALESCE(t.nombre_tipo, 'No reconocido'), ', ')
        FROM exp.documentos d
        LEFT JOIN exp.catalogo_campos t ON t.tipo = d.tipo
        WHERE d.expediente_id = e.id)                              AS tipos_documento
FROM exp.expedientes e
JOIN exp.catalogo_procesos p ON p.clave = e.proceso;

CREATE VIEW mcp.reglas AS
SELECT r.expediente_id,
       r.grupo,
       r.nombre,
       r.estado,
       CASE WHEN r.regla IN ('titular', 'cruce') THEN 'Detalle omitido: compara nombres de personas.' ELSE r.detalle END AS detalle,
       r.norma,
       r.evaluado_en
FROM exp.reglas r;

CREATE VIEW mcp.eventos AS
SELECT v.expediente_id,
       v.etapa,
       v.estado,
       regexp_replace(v.mensaje, '«[^»]+\.pdf»', 'un documento', 'gi') AS mensaje,
       v.duracion_ms,
       v.intento,
       v.ts,
       v.detalle ->> 'tipo'                                        AS tipo_error,
       v.detalle ->> 'proveedor'                                   AS proveedor
FROM exp.eventos v;

CREATE VIEW mcp.indicadores AS
SELECT "ID expediente"          AS expediente_id,
       "Fecha"                  AS fecha,
       "Proceso"                AS proceso,
       "Canal"                  AS canal,
       "Resultado"              AS resultado,
       "Minutos de revisión"    AS minutos_revision,
       "Segundos de pipeline"   AS segundos_pipeline,
       "Horas de ciclo"         AS horas_ciclo,
       "Cerrado"                AS cerrado,
       "Dentro de SLA"          AS dentro_sla,
       "Re-trabajo"             AS retrabajo,
       "Monto (S/)"             AS monto
FROM bi.expedientes;

CREATE VIEW mcp.etapas AS
SELECT "Fecha"             AS fecha,
       "Etapa"             AS etapa,
       "Orden de la etapa" AS orden,
       "Estado"            AS estado,
       "Duración (s)"      AS duracion_s,
       "Respaldo"          AS respaldo
FROM bi.etapas;

CREATE VIEW mcp.llamadas_modelo AS
SELECT "Fecha"         AS fecha,
       "Origen"        AS origen,
       "Operación"     AS operacion,
       "Proveedor"     AS proveedor,
       "Modelo"        AS modelo,
       "Resultado"     AS resultado,
       "Tipo de error" AS tipo_error,
       "Duración (ms)" AS duracion_ms
FROM bi.llamadas_modelo;

CREATE VIEW mcp.carga_analistas AS
SELECT COALESCE(e.asignado_a, 'Sin asignar') AS analista,
       e.estado,
       count(*)                              AS expedientes,
       count(*) FILTER (WHERE e.sla_vence < now() + interval '24 hours') AS sla_en_riesgo,
       min(e.creado_en)                      AS mas_antiguo
FROM exp.expedientes e
WHERE e.cerrado_en IS NULL
GROUP BY 1, 2;
