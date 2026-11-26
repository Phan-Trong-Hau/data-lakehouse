"""Where bytes and metadata live: local directory + SQLite, or S3 (MinIO) + Postgres."""

import fcntl
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pyarrow as pa
from deltalake import CommitProperties, DeltaTable, Transaction, write_deltalake
from pyarrow import fs

_SQL = Path(__file__).parent / "sql"
DDL = [(_SQL / f).read_text() for f in ("001_meta.sql", "003_block.sql")]


class Lake:
    """A lakehouse root. `s3://bucket/prefix` reads credentials from the environment."""

    def __init__(self, root: Path | str, options: dict[str, str] | None = None):
        self.root = str(root).rstrip("/")
        self.options = options
        self.s3 = self.root.startswith("s3://")
        if self.s3 and options is None:
            self.options = s3_options()
        if self.s3:
            o = self.options
            host = o["AWS_ENDPOINT_URL"].split("://")[1]
            self.files: fs.FileSystem = fs.S3FileSystem(
                access_key=o["AWS_ACCESS_KEY_ID"], secret_key=o["AWS_SECRET_ACCESS_KEY"],
                endpoint_override=host, scheme="http", region="us-east-1",
                allow_bucket_creation=False)
        else:
            Path(self.root).mkdir(parents=True, exist_ok=True)
            self.files = fs.LocalFileSystem()

    def uri(self, name: str) -> str:
        return f"{self.root}/{name}"

    def _path(self, name: str) -> str:
        return self.uri(name).removeprefix("s3://")

    def put(self, name: str, data: bytes) -> str:
        """Content-addressed object: identical bytes may be written again safely."""
        path = self._path(name)
        if not self.s3:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(f"{path}.{os.getpid()}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        else:
            with self.files.open_output_stream(path) as f:
                f.write(data)
        return self.uri(name)

    def get(self, name: str) -> bytes:
        with self.files.open_input_stream(self._path(name)) as f:
            return f.read()

    def exists(self, name: str) -> bool:
        return DeltaTable.is_deltatable(self.uri(name), storage_options=self.options)

    def delta(self, name: str, version: int | None = None) -> DeltaTable:
        return DeltaTable(self.uri(name), version=version, storage_options=self.options)

    def read(self, name: str, schema: pa.Schema | None = None) -> pa.Table:
        if not self.exists(name) and schema is not None:
            return schema.empty_table()
        return self.delta(name).to_pyarrow_table()

    def append_once(self, name: str, token: str, rows: pa.Table) -> bool:
        """Append unless `token` was committed. The token is a Delta `txn` action, so it
        survives log checkpointing and cleanup (commit history does not)."""
        if self.exists(name) and self.delta(name).transaction_version(token) is not None:
            return False
        write_deltalake(
            self.uri(name), rows, mode="append", storage_options=self.options,
            commit_properties=CommitProperties(
                custom_metadata={"batch_id": token},
                app_transactions=[Transaction(app_id=token, version=1)]),
        )
        return True


def s3_options() -> dict[str, str]:
    return {
        "AWS_ENDPOINT_URL": os.environ["LAKE_S3_ENDPOINT"],
        "AWS_ACCESS_KEY_ID": os.environ["LAKE_S3_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["LAKE_S3_SECRET"],
        "AWS_REGION": "us-east-1",
        "AWS_ALLOW_HTTP": "true",
        "aws_conditional_put": "etag",  # put-if-absent: no rename on object stores
    }


class SqliteMeta:
    """Single-host metadata. Locks with flock, released by the kernel when a process dies."""

    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        for ddl in DDL:
            self.execute(ddl)

    def execute(self, sql: str, args: tuple = ()) -> list[tuple]:
        db = sqlite3.connect(self.folder / "meta.db", timeout=30)
        try:
            with db:
                return db.execute(sql, args).fetchall()
        finally:
            db.close()

    @contextmanager
    def lease(self, source: str):
        name = hashlib.sha256(source.encode()).hexdigest()[:16]
        with (self.folder / f".lock-{name}").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield


class PostgresMeta:
    """Advisory lock per source, held by a session, so it disappears with a dead process."""

    def __init__(self, dsn: str):
        self.dsn = dsn
        for ddl in DDL:
            self.execute(ddl)

    def execute(self, sql: str, args: tuple = ()) -> list[tuple]:
        import psycopg

        with psycopg.connect(self.dsn) as con:
            cur = con.execute(sql.replace("?", "%s"), args)
            return cur.fetchall() if cur.description else []

    @contextmanager
    def lease(self, source: str):
        import psycopg

        key = int.from_bytes(hashlib.sha256(source.encode()).digest()[:8], signed=True)
        with psycopg.connect(self.dsn, autocommit=True) as con:
            con.execute("SELECT pg_advisory_lock(%s)", (key,))
            yield
