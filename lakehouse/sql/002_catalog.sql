CREATE TABLE IF NOT EXISTS dataset (
  name text PRIMARY KEY, layer text NOT NULL CHECK (layer IN ('bronze','silver','gold')),
  uri text NOT NULL, format text NOT NULL DEFAULT 'delta', owner text NOT NULL,
  classification text NOT NULL DEFAULT 'internal');
CREATE TABLE IF NOT EXISTS policy (
  id uuid PRIMARY KEY, role text NOT NULL, resource text NOT NULL,
  row_predicate jsonb, denied_columns text[] NOT NULL DEFAULT '{}',
  masked_columns jsonb NOT NULL DEFAULT '{}', version int NOT NULL, active boolean NOT NULL);
CREATE TABLE IF NOT EXISTS audit_event (
  seq bigserial PRIMARY KEY, at timestamptz NOT NULL, actor text NOT NULL, purpose text,
  decision text NOT NULL, reason text NOT NULL, sql_hash text, tables text[],
  snapshot jsonb, est_bytes bigint, actual_bytes bigint, rows_out bigint,
  prev_hash bytea NOT NULL, hash bytea NOT NULL);
