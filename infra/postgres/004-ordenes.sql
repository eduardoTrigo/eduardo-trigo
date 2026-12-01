\set ON_ERROR_STOP on
\getenv app_user PIA3_POSTGRES_APP_USER

BEGIN;
SELECT pg_advisory_xact_lock(49304);
SET LOCAL search_path = pg_catalog, public;
SELECT to_regnamespace('ordenes') IS NULL AS inicializar \gset
\if :inicializar
CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;
CREATE SCHEMA ordenes;

CREATE TABLE ordenes.esquema (
    version integer PRIMARY KEY CHECK (version = 1),
    huella text NOT NULL
);

CREATE TABLE ordenes.incidente (
    correlation_id text PRIMARY KEY CHECK (correlation_id <> '')
);
CREATE TABLE ordenes.evento (
    id text PRIMARY KEY CHECK (id <> ''),
    correlation_id text NOT NULL REFERENCES ordenes.incidente,
    payload jsonb NOT NULL CHECK (payload ->> 'tipo' IS NOT DISTINCT FROM 'Escalado')
);
CREATE TABLE ordenes.inbox (
    evento_id text NOT NULL REFERENCES ordenes.evento,
    revision bigint NOT NULL CHECK (revision >= 0),
    evidencia jsonb,
    huella text NOT NULL CHECK (huella ~ '^[0-9a-f]{64}$'),
    recibido_en timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (evento_id, revision),
    CHECK ((revision = 0 AND evidencia IS NULL) OR (revision > 0 AND jsonb_typeof(evidencia) = 'object'
           AND evidencia IS NOT NULL))
);
CREATE TABLE ordenes.orden (
    id text PRIMARY KEY CHECK (id <> ''),
    correlation_id text NOT NULL REFERENCES ordenes.incidente,
    revision bigint NOT NULL CHECK (revision >= 0)
);
CREATE TABLE ordenes.revision (
    orden_id text NOT NULL REFERENCES ordenes.orden,
    revision bigint NOT NULL CHECK (revision >= 0),
    estado text NOT NULL CHECK (estado IN ('Borrador', 'PendienteAprobacion', 'Aprobada', 'Rechazada',
        'Ejecutada', 'Observada', 'Cerrada', 'Certificada')),
    ts timestamptz NOT NULL,
    documento jsonb NOT NULL,
    snapshot jsonb,
    version integer NOT NULL CHECK (version = 1),
    costo_usd numeric CHECK (costo_usd >= 0 AND costo_usd < 'Infinity'::numeric),
    PRIMARY KEY (orden_id, revision),
    CHECK (documento #>> '{identidad,id}' IS NOT DISTINCT FROM orden_id),
    CHECK (documento #>> '{identidad,revision}' IS NOT DISTINCT FROM revision::text),
    CHECK (documento ->> 'estado' IS NOT DISTINCT FROM estado)
);
ALTER TABLE ordenes.orden ADD FOREIGN KEY (id, revision)
    REFERENCES ordenes.revision (orden_id, revision) DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE ordenes.comando (
    id text PRIMARY KEY CHECK (id <> ''),
    orden_id text NOT NULL,
    revision_esperada bigint NOT NULL,
    revision_resultado bigint NOT NULL,
    accion text NOT NULL,
    actor text NOT NULL,
    correlation_id text NOT NULL REFERENCES ordenes.incidente,
    ts timestamptz NOT NULL,
    huella text NOT NULL CHECK (huella ~ '^[0-9a-f]{64}$'),
    resultado jsonb NOT NULL CHECK (jsonb_typeof(resultado) = 'object'),
    FOREIGN KEY (orden_id, revision_esperada) REFERENCES ordenes.revision,
    FOREIGN KEY (orden_id, revision_resultado) REFERENCES ordenes.revision,
    CHECK (revision_resultado BETWEEN revision_esperada AND revision_esperada + 1)
);

CREATE TABLE ordenes.saldo (
    codigo text NOT NULL,
    almacen text NOT NULL CHECK (almacen IN ('yacimiento', 'central')),
    unidad text NOT NULL,
    cantidad numeric NOT NULL CHECK (cantidad BETWEEN 0 AND 1000000 AND trunc(cantidad, 6) = cantidad),
    apertura jsonb NOT NULL CHECK (jsonb_typeof(apertura) = 'object'),
    PRIMARY KEY (codigo, almacen)
);
CREATE TABLE ordenes.reserva_material (
    orden_id text NOT NULL,
    revision bigint NOT NULL,
    codigo text NOT NULL,
    almacen text NOT NULL,
    cantidad numeric NOT NULL CHECK (cantidad > 0 AND cantidad <= 1000000 AND trunc(cantidad, 6) = cantidad),
    fuente jsonb NOT NULL CHECK (jsonb_typeof(fuente) = 'object'),
    liberada_en timestamptz,
    PRIMARY KEY (orden_id, revision, codigo),
    FOREIGN KEY (codigo, almacen) REFERENCES ordenes.saldo,
    FOREIGN KEY (orden_id, revision) REFERENCES ordenes.revision
);
CREATE INDEX reserva_material_activa ON ordenes.reserva_material (codigo, almacen) WHERE liberada_en IS NULL;
CREATE TABLE ordenes.reserva_bomba (
    orden_id text NOT NULL,
    revision bigint NOT NULL,
    equipo text NOT NULL,
    ventana tstzrange NOT NULL CHECK (NOT isempty(ventana) AND NOT lower_inf(ventana)
        AND NOT upper_inf(ventana) AND lower_inc(ventana) AND NOT upper_inc(ventana)),
    fuente jsonb NOT NULL CHECK (jsonb_typeof(fuente) = 'object'),
    liberada_en timestamptz,
    PRIMARY KEY (orden_id, revision, equipo),
    FOREIGN KEY (orden_id, revision) REFERENCES ordenes.revision,
    EXCLUDE USING gist (equipo WITH =, ventana WITH &&) WHERE (liberada_en IS NULL)
);

CREATE TABLE ordenes.outbox (
    orden_id text NOT NULL,
    revision bigint NOT NULL,
    topico text NOT NULL CHECK (topico = 'sistema/ordenes'),
    payload jsonb NOT NULL CHECK (payload ->> 'id' IS NOT DISTINCT FROM orden_id),
    estado text NOT NULL DEFAULT 'pendiente' CHECK (
        estado IN ('pendiente', 'reclamado', 'enviando', 'enviado', 'ambiguo', 'bloqueado')),
    intentos integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    proximo_intento timestamptz NOT NULL DEFAULT clock_timestamp(),
    reclamo uuid,
    lease_hasta timestamptz,
    creado_en timestamptz NOT NULL DEFAULT clock_timestamp(),
    enviado_en timestamptz,
    motivo text,
    valido_desde timestamptz,
    valido_hasta timestamptz,
    PRIMARY KEY (orden_id, revision),
    FOREIGN KEY (orden_id, revision) REFERENCES ordenes.revision,
    CHECK ((estado IN ('reclamado', 'enviando')) = (reclamo IS NOT NULL)),
    CHECK ((reclamo IS NULL) = (lease_hasta IS NULL)),
    CHECK ((estado = 'enviado') = (enviado_en IS NOT NULL)),
    CHECK ((payload ->> 'estado' = 'Aprobada') IS NOT DISTINCT FROM (valido_desde IS NOT NULL)),
    CHECK ((valido_desde IS NULL AND valido_hasta IS NULL) OR
           (valido_desde IS NOT NULL AND valido_hasta IS NOT NULL AND valido_hasta > valido_desde))
);
CREATE INDEX outbox_pendiente ON ordenes.outbox (proximo_intento, creado_en) WHERE estado = 'pendiente';
CREATE INDEX outbox_lease ON ordenes.outbox (lease_hasta) WHERE lease_hasta IS NOT NULL;
CREATE TABLE ordenes.conciliacion (
    id text PRIMARY KEY,
    orden_id text NOT NULL,
    revision bigint NOT NULL,
    documento jsonb NOT NULL CHECK (jsonb_typeof(documento) = 'object'),
    FOREIGN KEY (orden_id, revision) REFERENCES ordenes.outbox
);
CREATE TABLE ordenes.checkpoint (
    thread_id text PRIMARY KEY CHECK (thread_id <> ''),
    correlation_id text NOT NULL REFERENCES ordenes.incidente,
    revision bigint NOT NULL CHECK (revision >= 0),
    documento jsonb NOT NULL,
    CHECK (documento ->> 'thread_id' IS NOT DISTINCT FROM thread_id),
    CHECK (documento ->> 'correlation_id' IS NOT DISTINCT FROM correlation_id),
    CHECK (documento ->> 'revision' IS NOT DISTINCT FROM revision::text),
    CHECK (documento ->> 'version_esquema' IS NOT DISTINCT FROM '1')
);

CREATE FUNCTION ordenes.huella_esquema() RETURNS text LANGUAGE sql STABLE
SET search_path = pg_catalog AS $$
    SELECT md5(string_agg(item, E'\n' ORDER BY item COLLATE "C"))
    FROM (
        SELECT concat_ws('|', 'col', c.relname, a.attnum, a.attname, a.atttypid::regtype, a.atttypmod,
                         a.attnotnull, pg_get_expr(d.adbin, d.adrelid)) AS item
        FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
        LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        WHERE c.relnamespace = 'ordenes'::regnamespace AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
        UNION ALL
        SELECT concat_ws('|', 'con', conrelid::regclass, conname, pg_get_constraintdef(oid))
        FROM pg_constraint WHERE connamespace = 'ordenes'::regnamespace
        UNION ALL
        SELECT concat_ws('|', 'idx', c.relname, pg_get_indexdef(c.oid))
        FROM pg_class c WHERE c.relnamespace = 'ordenes'::regnamespace AND c.relkind = 'i'
    ) AS definiciones;
$$;
INSERT INTO ordenes.esquema (version, huella) VALUES (1, ordenes.huella_esquema());
\else
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM ordenes.esquema WHERE version = 1 AND huella = ordenes.huella_esquema()) THEN
        RAISE EXCEPTION 'Esquema de órdenes incompatible con la migración 004';
    END IF;
END
$$;
\endif

-- La evaluación actual ya se confirmaba en el comando. Completar los documentos
-- anteriores con ese resultado exacto y conservar la evaluación histórica.
WITH autorizaciones AS (
    SELECT a.orden_id, a.revision, c.resultado->'evaluacion' AS evaluacion
    FROM ordenes.revision a JOIN ordenes.comando c
      ON (c.orden_id, c.revision_resultado) = (a.orden_id, a.revision)
    WHERE a.estado = 'Aprobada' AND a.documento->>'evaluacion_aprobacion' IS NULL
      AND c.accion IN ('aprobar', 'aprobar_automaticamente') AND c.revision_resultado = c.revision_esperada + 1
      AND c.resultado->'orden' = a.documento
      AND c.resultado #> '{evaluacion,identidad}' = a.documento #> '{liberacion,identidad}'
      AND c.resultado #> '{evaluacion,plan_publicable}' = a.documento->'plan'
      AND c.resultado #> '{evaluacion,identidad}' = a.snapshot->'identidad'
      AND c.resultado #>> '{evaluacion,instante}' = a.snapshot->>'instante'
      AND c.resultado #>> '{evaluacion,referencia_catalogo}' = a.snapshot #>> '{catalogo,revision}'
)
UPDATE ordenes.revision r
SET documento = jsonb_set(r.documento, '{evaluacion_aprobacion}', a.evaluacion),
    costo_usd = (a.evaluacion->>'costo_repuestos_usd')::numeric
FROM autorizaciones a
WHERE r.orden_id = a.orden_id AND r.revision >= a.revision AND r.documento->>'evaluacion_aprobacion' IS NULL;

UPDATE ordenes.comando c
SET resultado = jsonb_set(c.resultado, '{orden,evaluacion_aprobacion}', r.documento->'evaluacion_aprobacion')
FROM ordenes.revision r
WHERE (r.orden_id, r.revision) = (c.orden_id, c.revision_resultado)
  AND r.documento->>'evaluacion_aprobacion' IS NOT NULL
  AND c.resultado #>> '{orden,evaluacion_aprobacion}' IS NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM ordenes.revision
               WHERE estado IN ('Aprobada', 'Ejecutada', 'Observada', 'Cerrada', 'Certificada')
                 AND documento->>'evaluacion_aprobacion' IS NULL) THEN
        RAISE EXCEPTION 'Una aprobación histórica carece de un resultado de comando comprobable';
    END IF;
END
$$;

REVOKE ALL ON SCHEMA ordenes FROM PUBLIC;
REVOKE ALL ON FUNCTION ordenes.huella_esquema() FROM PUBLIC;
GRANT USAGE ON SCHEMA ordenes TO :"app_user";
GRANT SELECT ON ALL TABLES IN SCHEMA ordenes TO :"app_user";
GRANT INSERT ON ordenes.incidente, ordenes.evento, ordenes.inbox, ordenes.orden, ordenes.revision,
    ordenes.comando, ordenes.saldo, ordenes.reserva_material, ordenes.reserva_bomba, ordenes.outbox,
    ordenes.conciliacion, ordenes.checkpoint TO :"app_user";
GRANT UPDATE (revision) ON ordenes.orden TO :"app_user";
GRANT UPDATE (liberada_en) ON ordenes.reserva_material, ordenes.reserva_bomba TO :"app_user";
GRANT UPDATE (estado, intentos, proximo_intento, reclamo, lease_hasta, enviado_en, motivo)
    ON ordenes.outbox TO :"app_user";
GRANT UPDATE (revision, documento) ON ordenes.checkpoint TO :"app_user";
COMMIT;
