"""Private immutable files addressed by server-generated identifiers."""
import hashlib
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

MAX_BYTES = 50 * 1024 * 1024


class Originals:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def path(self, workspace: UUID, document: UUID, version: UUID) -> Path:
        return self.root / workspace.hex / document.hex / version.hex

    def register_original(self, conn, workspace: UUID, document: UUID, source) -> UUID:
        digest = hashlib.sha256()
        size = 0
        with NamedTemporaryFile(dir=self.root) as staged:
            while chunk := source.read(65536):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("Original exceeds the file size limit")
                digest.update(chunk)
                staged.write(chunk)
            if not size:
                raise ValueError("Original is empty")
            staged.flush()
            os.fsync(staged.fileno())

            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(document),))
                row = conn.execute("""
                    SELECT id FROM edi.documents WHERE workspace_id=%s AND id=%s
                """, (workspace, document)).fetchone()
                if row is None:
                    raise ValueError("Unknown document")
                prior = conn.execute("""
                    SELECT id FROM edi.versions WHERE workspace_id=%s AND document_id=%s AND sha256=%s
                """, (workspace, document, digest.digest())).fetchone()
                if prior:
                    return prior["id"]
                version = uuid4()
                conn.execute("""
                    INSERT INTO edi.versions (workspace_id, document_id, id, sha256, size_bytes, version_no)
                    SELECT %s, %s, %s, %s, %s, COALESCE(MAX(version_no), 0) + 1
                    FROM edi.versions WHERE workspace_id=%s AND document_id=%s
                """, (workspace, document, version, digest.digest(), size, workspace, document))
                target = self.path(workspace, document, version)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                os.link(staged.name, target)
                # Keep an orphan on uncertain commit. A reader always requires committed metadata.
                return version

    def verified_bytes(self, workspace: UUID, document: UUID, version: UUID,
                       size: int, digest: bytes) -> bytes | None:
        if not 0 < size <= MAX_BYTES:
            return None
        try:
            fd = os.open(self.path(workspace, document, version), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as original:
                info = os.fstat(original.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                    return None
                snapshot = original.read(size + 1)
        except OSError:
            return None
        if len(snapshot) == size and hashlib.sha256(snapshot).digest() == digest:
            return snapshot
        return None

    def orphans(self, conn):
        registered = {
            self.path(row["workspace_id"], row["document_id"], row["id"])
            for row in conn.execute("SELECT workspace_id, document_id, id FROM edi.versions")
        }
        return sorted(path for path in self.root.glob("*/*/*") if path.is_file() and path not in registered)
