"""Create buckets, the least-privilege storage user and the Postgres app role. Safe to rerun."""

import os
import time
from pathlib import Path

import psycopg
from minio import Minio, MinioAdmin
from minio.credentials import StaticProvider
from minio.versioningconfig import ENABLED, VersioningConfig
from psycopg import sql

HOST = os.environ["LAKE_S3_ENDPOINT"].split("://")[1]
BUCKET, ROOT = "lake", Path(__file__).resolve().parent.parent
POLICY = {"Version": "2012-10-17", "Statement": [
    {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
     "Resource": [f"arn:aws:s3:::{BUCKET}"]},
    {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject",
                                   "s3:AbortMultipartUpload"],
     "Resource": [f"arn:aws:s3:::{BUCKET}/dev/*", f"arn:aws:s3:::{BUCKET}/test/*"]}]}

SOURCE = """
CREATE SCHEMA IF NOT EXISTS crm;
CREATE TABLE IF NOT EXISTS crm.student(
  student_id text PRIMARY KEY, full_name text NOT NULL, city text, status text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now());
ALTER TABLE crm.student REPLICA IDENTITY FULL;
GRANT USAGE ON SCHEMA crm TO cdc;
GRANT SELECT ON ALL TABLES IN SCHEMA crm TO cdc;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_publication WHERE pubname='lake') THEN
    CREATE PUBLICATION lake FOR TABLE crm.student;
  END IF;
END $$;
"""


def wait(what, seconds=60):
    end = time.monotonic() + seconds
    while True:
        try:
            return what()
        except Exception:
            if time.monotonic() > end:
                raise
            time.sleep(1)


def storage():
    user, pw = os.environ["MINIO_ROOT_USER"], os.environ["MINIO_ROOT_PASSWORD"]
    c = Minio(endpoint=HOST, access_key=user, secret_key=pw, secure=False)
    for b in (BUCKET, "private"):  # 'private' exists so doctor can prove the app cannot read it
        if not wait(lambda b=b: c.bucket_exists(b)):
            c.make_bucket(b)
    c.set_bucket_versioning(BUCKET, VersioningConfig(ENABLED))
    admin = MinioAdmin(endpoint=HOST, credentials=StaticProvider(user, pw), secure=False)
    admin.user_add(os.environ["LAKE_S3_KEY"], os.environ["LAKE_S3_SECRET"])
    admin.policy_add("lake-app", policy=POLICY)
    try:
        admin.attach_policy(["lake-app"], user=os.environ["LAKE_S3_KEY"])
    except Exception as e:
        if "already in effect" not in str(e):
            raise


def catalog():
    dsn = f"postgresql://postgres:{os.environ['POSTGRES_PASSWORD']}@127.0.0.1:9110/lakehouse"
    with wait(lambda: psycopg.connect(dsn)) as con:
        pw = sql.Literal(os.environ["LAKE_PG_PASSWORD"])
        if not con.execute("SELECT 1 FROM pg_roles WHERE rolname='lake_app'").fetchone():
            con.execute("CREATE ROLE lake_app LOGIN")
        con.execute(sql.SQL("ALTER ROLE lake_app PASSWORD {}").format(pw))
        con.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        con.execute("CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION lake_app")
        con.execute("ALTER ROLE lake_app SET search_path = app")
    with psycopg.connect(dsn, autocommit=True) as con:
        if not con.execute("SELECT 1 FROM pg_database WHERE datname='source'").fetchone():
            con.execute("CREATE DATABASE source")
        con.execute("REVOKE CONNECT ON DATABASE source FROM PUBLIC")
    with psycopg.connect(dsn.replace("/lakehouse", "/source")) as con:
        if not con.execute("SELECT 1 FROM pg_roles WHERE rolname='cdc'").fetchone():
            con.execute("CREATE ROLE cdc LOGIN REPLICATION")
        con.execute(sql.SQL("ALTER ROLE cdc PASSWORD {}").format(
            sql.Literal(os.environ["CDC_PASSWORD"])))
        con.execute("GRANT CONNECT ON DATABASE source TO cdc")
        con.execute(SOURCE)
    with psycopg.connect(os.environ["LAKE_PG_DSN"]) as con:
        for f in sorted((ROOT / "lakehouse/sql").glob("*.sql")):
            con.execute(f.read_text())


storage()
catalog()
print("bootstrap ok")
