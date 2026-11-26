"""Write .env once, with random secrets, readable by the owner only."""

import os
import secrets
from pathlib import Path

path = Path(__file__).resolve().parent.parent / ".env"
try:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    raise SystemExit(0) from None
pw = {k: secrets.token_hex(16) for k in ("root", "pg", "app_pg", "app_s3", "cdc")}
with os.fdopen(fd, "w") as f:
    f.write(f"""MINIO_ROOT_USER=root-{secrets.token_hex(4)}
MINIO_ROOT_PASSWORD={pw['root']}
POSTGRES_PASSWORD={pw['pg']}
LAKE_PG_PASSWORD={pw['app_pg']}
LAKE_PG_DSN=postgresql://lake_app:{pw['app_pg']}@127.0.0.1:9110/lakehouse
LAKE_S3_ENDPOINT=http://127.0.0.1:9100
LAKE_S3_KEY=lake-app
LAKE_S3_SECRET={pw['app_s3']}
CDC_PASSWORD={pw['cdc']}
KAFKA=127.0.0.1:9120
LAKE_PEPPER={secrets.token_hex(24)}
""")
