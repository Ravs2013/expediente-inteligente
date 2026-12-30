-- Esquema inicial.
--   acceso     cuentas de usuario
--   exp        expedientes, documentos, campos, reglas, eventos y auditoría
--   asistente  conversaciones, turnos y valoraciones del asistente
--   obs        llamadas a los proveedores de modelos
--   bi, mcp    vistas de lectura (R__vistas_de_lectura.sql)

CREATE SCHEMA acceso;
CREATE SCHEMA exp;
CREATE SCHEMA asistente;
CREATE SCHEMA obs;

-- ------------------------------------------------------------------ acceso
CREATE TABLE acceso.usuarios (
    usuario           TEXT PRIMARY KEY,
    nombre            TEXT NOT NULL,
    rol               TEXT NOT NULL CHECK (rol IN ('supervisor', 'analista', 'auditor')),
    equipo            TEXT,
    clave_hash        TEXT NOT NULL,
    clave_temporal    BOOLEAN NOT NULL DEFAULT TRUE,
    activo            BOOLEAN NOT NULL DEFAULT TRUE,
    version_sesion    INT NOT NULL DEFAULT 1,
    intentos_fallidos INT NOT NULL DEFAULT 0,
    bloqueado_hasta   TIMESTAMPTZ,
    creado_por        TEXT NOT NULL,
    creado_en         TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_acceso     TIMESTAMPTZ
);

-- ------------------------------------------------------------------ expedientes
CREATE TABLE exp.catalogo_procesos (
    clave              TEXT PRIMARY KEY,
    nombre             TEXT NOT NULL,
    equipo             TEXT NOT NULL,
    sla_horas          INT,
    minutos_referencia INT NOT NULL,
    descripcion        TEXT NOT NULL,
    orden              INT NOT NULL
);

CREATE TABLE exp.catalogo_campos (
    tipo        TEXT NOT NULL,
    clave       TEXT NOT NULL,
    nombre_tipo TEXT NOT NULL,
    etiqueta    TEXT NOT NULL,
    tipo_dato   TEXT NOT NULL,
    sensible    BOOLEAN NOT NULL,
    orden       INT NOT NULL,
    PRIMARY KEY (tipo, clave)
);

CREATE SEQUENCE exp.secuencia_expediente START 1;

CREATE TABLE exp.expedientes (
    id               TEXT PRIMARY KEY,
    proceso          TEXT NOT NULL REFERENCES exp.catalogo_procesos (clave),
    canal            TEXT NOT NULL,
    region           TEXT NOT NULL,
    estado           TEXT NOT NULL DEFAULT 'recibido'
                     CHECK (estado IN ('recibido', 'procesando', 'listo', 'observado', 'en_revision', 'derivado', 'cerrado', 'error')),
    etapa_actual     TEXT,
    cliente          TEXT,
    dni              TEXT,
    solicitud        JSONB NOT NULL DEFAULT '{}'::jsonb,
    tipo_ingreso     TEXT,
    resultado        TEXT,
    decision         JSONB,
    decision_final   TEXT,
    nota_final       TEXT,
    decidido_por     TEXT,
    decidido_en      TIMESTAMPTZ,
    asignado_a       TEXT,
    creado_por       TEXT NOT NULL,
    sla_vence        TIMESTAMPTZ,
    error            JSONB,
    intentos         INT NOT NULL DEFAULT 0,
    minutos_revision NUMERIC(10, 2) NOT NULL DEFAULT 0,
    ahorro_mensual   NUMERIC(12, 2),
    creado_en        TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en   TIMESTAMPTZ NOT NULL DEFAULT now(),
    procesado_en     TIMESTAMPTZ,
    cerrado_en       TIMESTAMPTZ
);
CREATE INDEX expedientes_estado_idx ON exp.expedientes (estado, creado_en DESC);
CREATE INDEX expedientes_proceso_idx ON exp.expedientes (proceso, creado_en DESC);

CREATE TABLE exp.documentos (
    id                      TEXT PRIMARY KEY,
    expediente_id           TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    orden                   INT NOT NULL,
    nombre_archivo          TEXT NOT NULL,
    ruta                    TEXT,
    sha256                  TEXT,
    bytes                   INT,
    paginas                 INT,
    tiene_texto             BOOLEAN,
    caracteres_texto        INT,
    tipo                    TEXT,
    tipo_corregido          BOOLEAN NOT NULL DEFAULT FALSE,
    confianza_clasificacion NUMERIC(5, 4),
    estado                  TEXT NOT NULL DEFAULT 'recibido'
                            CHECK (estado IN ('recibido', 'invalido', 'clasificado', 'no_reconocido', 'extraido')),
    proveedor               TEXT,
    modelo                  TEXT,
    respaldo                BOOLEAN,
    modo_extraccion         TEXT,
    duracion_ms             INT,
    error                   JSONB,
    creado_en               TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX documentos_expediente_idx ON exp.documentos (expediente_id, orden);

CREATE TABLE exp.campos (
    documento_id      TEXT NOT NULL REFERENCES exp.documentos (id) ON DELETE CASCADE,
    expediente_id     TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    clave             TEXT NOT NULL,
    valor             JSONB,
    evidencia         TEXT,
    pagina            INT,
    confianza         NUMERIC(5, 4),
    valor_corregido   JSONB,
    corregido_por     TEXT,
    corregido_en      TIMESTAMPTZ,
    motivo_correccion TEXT,
    PRIMARY KEY (documento_id, clave)
);
CREATE INDEX campos_expediente_idx ON exp.campos (expediente_id);

CREATE TABLE exp.reglas (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expediente_id TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    documento_id  TEXT,
    grupo         TEXT NOT NULL,
    regla         TEXT NOT NULL,
    nombre        TEXT NOT NULL,
    estado        TEXT NOT NULL CHECK (estado IN ('ok', 'alerta', 'falla', 'na')),
    detalle       TEXT,
    norma         TEXT,
    evaluado_en   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX reglas_expediente_idx ON exp.reglas (expediente_id);

CREATE TABLE exp.eventos (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expediente_id TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    documento_id  TEXT,
    etapa         TEXT NOT NULL,
    estado        TEXT NOT NULL,
    mensaje       TEXT NOT NULL,
    detalle       JSONB,
    duracion_ms   INT,
    intento       INT NOT NULL DEFAULT 1,
    actor         TEXT NOT NULL,
    ts            TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX eventos_expediente_idx ON exp.eventos (expediente_id, id);

CREATE TABLE exp.etapas (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expediente_id TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    etapa         TEXT NOT NULL,
    intento       INT NOT NULL DEFAULT 1,
    estado        TEXT NOT NULL,
    inicio        TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    fin           TIMESTAMPTZ,
    duracion_ms   INT,
    proveedor     TEXT,
    respaldo      BOOLEAN NOT NULL DEFAULT FALSE,
    tipo_error    TEXT
);
CREATE INDEX etapas_expediente_idx ON exp.etapas (expediente_id);

CREATE TABLE exp.acciones (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES exp.expedientes (id) ON DELETE CASCADE,
    usuario        TEXT NOT NULL,
    usuario_nombre TEXT NOT NULL,
    rol            TEXT NOT NULL,
    accion         TEXT NOT NULL,
    detalle        JSONB,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX acciones_expediente_idx ON exp.acciones (expediente_id, ts);

-- ------------------------------------------------------------------ asistente
CREATE TABLE asistente.hilos (
    hilo_id        TEXT PRIMARY KEY,
    usuario_hash   TEXT NOT NULL,
    creado_en      TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX hilos_actualizado_idx ON asistente.hilos (actualizado_en);

-- Los textos se guardan con los datos personales enmascarados.
CREATE TABLE asistente.turnos (
    turno_id         TEXT PRIMARY KEY,
    hilo_id          TEXT NOT NULL REFERENCES asistente.hilos (hilo_id) ON DELETE CASCADE,
    usuario_hash     TEXT NOT NULL,
    rol              TEXT NOT NULL,
    intencion        TEXT,
    pregunta         TEXT NOT NULL,
    respuesta        TEXT NOT NULL,
    contexto         JSONB,
    herramientas     JSONB NOT NULL DEFAULT '[]'::jsonb,
    citas            INT NOT NULL DEFAULT 0,
    latencia_ms      INT NOT NULL,
    tokens_entrada   INT NOT NULL DEFAULT 0,
    tokens_salida    INT NOT NULL DEFAULT 0,
    costo_usd        NUMERIC(12, 6) NOT NULL DEFAULT 0,
    bloqueado        BOOLEAN NOT NULL DEFAULT FALSE,
    motivo_bloqueo   TEXT,
    version_prompts  TEXT NOT NULL,
    muestreado       BOOLEAN NOT NULL DEFAULT FALSE,
    evaluacion       JSONB,
    creado_en        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX turnos_creado_idx ON asistente.turnos (creado_en);
CREATE INDEX turnos_por_evaluar_idx ON asistente.turnos (creado_en) WHERE muestreado AND evaluacion IS NULL;

CREATE TABLE asistente.valoraciones (
    turno_id     TEXT NOT NULL REFERENCES asistente.turnos (turno_id) ON DELETE CASCADE,
    usuario_hash TEXT NOT NULL,
    valor        SMALLINT NOT NULL CHECK (valor IN (-1, 1)),
    comentario   TEXT,
    creado_en    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (turno_id, usuario_hash)
);

-- ------------------------------------------------------------------ observabilidad de modelos
CREATE TABLE obs.llamadas_modelo (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL,
    servicio       TEXT NOT NULL,
    origen         TEXT NOT NULL,
    operacion      TEXT,
    proveedor      TEXT NOT NULL,
    modelo         TEXT NOT NULL,
    intento        INT NOT NULL,
    resultado      TEXT NOT NULL CHECK (resultado IN ('ok', 'error', 'omitido')),
    tipo_error     TEXT,
    estado_http    INT,
    duracion_ms    INT NOT NULL DEFAULT 0,
    espera_ms      INT NOT NULL DEFAULT 0,
    tokens_entrada INT,
    tokens_salida  INT,
    mensaje        TEXT,
    expediente_id  TEXT,
    documento_id   TEXT,
    hilo_id        TEXT,
    turno_id       TEXT,
    usuario_hash   TEXT
);
CREATE INDEX llamadas_ts_idx ON obs.llamadas_modelo (ts);
CREATE INDEX llamadas_expediente_idx ON obs.llamadas_modelo (expediente_id) WHERE expediente_id IS NOT NULL;
CREATE INDEX llamadas_turno_idx ON obs.llamadas_modelo (turno_id) WHERE turno_id IS NOT NULL;
