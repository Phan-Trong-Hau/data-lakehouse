CREATE TABLE IF NOT EXISTS ingest_block (
  source text NOT NULL, sha256 char(64) NOT NULL, actor text NOT NULL CHECK (actor <> ''),
  reason text NOT NULL CHECK (trim(reason) <> ''), at timestamptz NOT NULL,
  PRIMARY KEY (source, sha256));
