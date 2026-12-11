import os
from pathlib import Path


def database_url():
    value = os.environ.get("DATABASE_URL")
    if value:
        return value
    path = Path(".env")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, val = line.partition("=")
            if sep and key.strip() == "DATABASE_URL":
                return val.strip().strip('"\'')
    raise ValueError("Đặt DATABASE_URL trong môi trường hoặc .env")
