\set ON_ERROR_STOP on
\getenv app_user PIA3_POSTGRES_APP_USER

BEGIN;
CREATE SCHEMA IF NOT EXISTS auditoria;
CREATE TABLE IF NOT EXISTS auditoria.paso (
    id text PRIMARY KEY CHECK (id ~ '^[0-9a-f]{64}$'),
    nota_id text,
    correlation_id text,
    etapa text NOT NULL,
    ts_utc timestamptz NOT NULL,
    detalle jsonb NOT NULL CHECK (jsonb_typeof(detalle) = 'object' AND octet_length(detalle::text) <= 4096)
);
CREATE INDEX IF NOT EXISTS paso_por_nota ON auditoria.paso (nota_id, ts_utc, id);
CREATE INDEX IF NOT EXISTS paso_por_correlacion ON auditoria.paso (correlation_id, ts_utc, id);
CREATE INDEX IF NOT EXISTS paso_por_etapa ON auditoria.paso (etapa, ts_utc, id);
CREATE INDEX IF NOT EXISTS paso_por_fecha ON auditoria.paso (ts_utc, id);

REVOKE ALL ON SCHEMA auditoria FROM PUBLIC;
REVOKE ALL ON TABLE auditoria.paso FROM PUBLIC;
GRANT USAGE ON SCHEMA auditoria TO :"app_user";
GRANT INSERT, SELECT ON TABLE auditoria.paso TO :"app_user";
COMMIT;
