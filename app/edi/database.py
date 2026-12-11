"""Database access and explicit, transactional migrations."""
import hashlib
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def connect(dsn: str):
    return psycopg.connect(dsn, row_factory=dict_row)


def migrate(dsn: str, directory: Path) -> list[str]:
    paths = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    if not paths:
        raise ValueError(f"No migrations found under {directory}")
    applied = []
    with connect(dsn) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(438902006)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.edi_migrations (
                name text PRIMARY KEY, checksum text NOT NULL
            )
        """)
        for path in paths:
            source = path.read_bytes()
            checksum = hashlib.sha256(source).hexdigest()
            prior = conn.execute(
                "SELECT checksum FROM public.edi_migrations WHERE name=%s", (path.name,)
            ).fetchone()
            if prior:
                if prior["checksum"] != checksum:
                    raise ValueError(f"Migration checksum changed for {path.name}")
                continue
            conn.execute(source.decode("utf-8"))
            conn.execute("INSERT INTO public.edi_migrations VALUES (%s, %s)", (path.name, checksum))
            applied.append(path.name)
    return applied


if __name__ == "__main__":
    for name in migrate(os.environ["EDI_MIGRATION_DSN"], Path("migrations")):
        print(name)
