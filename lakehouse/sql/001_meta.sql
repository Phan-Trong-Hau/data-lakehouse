CREATE TABLE IF NOT EXISTS ingest_batch (
  batch_id text PRIMARY KEY, source text NOT NULL, object_uri text NOT NULL,
  sha256 char(64) NOT NULL, contract_version int NOT NULL,
  status text NOT NULL CHECK (status IN ('received','staged','committed','failed')),
  rows_in bigint, rows_ok bigint, rows_bad bigint, reason text,
  table_version bigint, started_at timestamptz NOT NULL, finished_at timestamptz,
  UNIQUE (source, sha256),
  CHECK (status <> 'committed' OR rows_in = rows_ok + rows_bad));
