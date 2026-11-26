"""Check the environment, including that what must be refused is refused."""

import io
import os
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import psycopg
from minio import Minio
from minio.error import S3Error

ROOT, checks = Path(__file__).resolve().parent.parent, []
app = Minio(endpoint=os.environ["LAKE_S3_ENDPOINT"].split("://")[1], access_key=os.environ["LAKE_S3_KEY"],
            secret_key=os.environ["LAKE_S3_SECRET"], secure=False)


def check(name, f):
    try:
        ok = bool(f())
    except Exception as e:  # noqa: BLE001
        ok, name = False, f"{name} [{type(e).__name__}]"
    checks.append(ok)
    print("ok  " if ok else "FAIL", name)


def denied(f):
    try:
        f()
    except S3Error as e:
        return e.code == "AccessDenied"
    except psycopg.errors.InsufficientPrivilege:
        return True
    return False


def localhost_only():
    out = subprocess.run(["ss", "-ltnH"], capture_output=True, text=True, check=True).stdout
    mine = [x.split()[3] for x in out.splitlines()
            if x.split()[3].rsplit(":", 1)[1] in ("9100", "9101", "9110")]
    return len(mine) == 3 and all(a.startswith("127.0.0.1:") for a in mine)


def put(name):
    return app.put_object("lake", name, io.BytesIO(b"x"), 1)


def anonymous():
    try:
        urllib.request.urlopen(os.environ["LAKE_S3_ENDPOINT"] + "/lake/", timeout=5)
    except urllib.error.HTTPError as e:
        return e.code == 403
    return False


def roundtrip():
    put("test/doctor")
    return app.get_object("lake", "test/doctor").read() == b"x"


def pg(sql):
    with psycopg.connect(os.environ["LAKE_PG_DSN"], connect_timeout=5) as con:
        return con.execute(sql).fetchone()


check(".env is private", lambda: stat.S_IMODE((ROOT / ".env").stat().st_mode) == 0o600)
check(".env is ignored by git", lambda: subprocess.run(
    ["git", "check-ignore", "-q", ".env"], check=False, cwd=ROOT).returncode == 0)
check("disk >= 5 GB", lambda: shutil.disk_usage(ROOT).free > 5e9)
check("ports listen on 127.0.0.1 only", localhost_only)
check("anonymous read refused", anonymous)
check("app can write and read its prefix", roundtrip)
check("app cannot write outside its prefixes",
      lambda: denied(lambda: put("x")))
check("app cannot read other bucket",
      lambda: denied(lambda: list(app.list_objects("private"))))
check("app cannot create bucket", lambda: denied(lambda: app.make_bucket("evil")))
check("app is not the MinIO root", lambda: os.environ["LAKE_S3_KEY"] != os.environ.get(
    "MINIO_ROOT_USER"))
check("catalog reachable", lambda: pg("SELECT count(*) FROM ingest_batch"))
check("app role is not superuser", lambda: pg(
    "SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user"
)[0] is False)
check("app cannot read password hashes", lambda: denied(lambda: pg(
    "SELECT * FROM pg_authid")))
sys.exit(0 if all(checks) else 1)
