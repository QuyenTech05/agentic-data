"""Document registration and PostgreSQL-backed parser jobs."""
import hashlib
import io
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.edi.database import connect
from app.edi.document_ir import DocumentIR
from app.edi.storage import Originals

MAX_ATTEMPTS = 3


def enqueue(conn, originals, actor, workspace, title, source, security_class, format, content):
    digest = hashlib.sha256(content).digest()
    # Dedup only among documents owned by this upload actor's authorized view.
    scope = f"upload:{workspace}:{actor}:{digest.hex()}:{security_class}:{format}"
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (scope,))
    prior = conn.execute("""
        SELECT j.id AS job_id, j.document_id, j.version_id
        FROM edi.ingestion_jobs j
        JOIN edi.versions v ON (v.workspace_id,v.document_id,v.id)=(j.workspace_id,j.document_id,j.version_id)
        JOIN edi.document_grants g ON (g.workspace_id,g.document_id)=(j.workspace_id,j.document_id)
        WHERE j.workspace_id=%s AND g.user_id=%s AND v.sha256=%s AND v.lifecycle='active'
          AND j.security_class=%s AND j.format=%s
        ORDER BY j.created_at LIMIT 1
    """, (workspace, actor, digest, security_class, format)).fetchone()
    if prior:
        return prior, False
    document, job = uuid4(), uuid4()
    conn.execute("INSERT INTO edi.documents VALUES (%s,%s,%s,%s)", (workspace, document, title, source))
    conn.execute("INSERT INTO edi.document_grants VALUES (%s,%s,%s)", (workspace, document, actor))
    version = originals.register_original(conn, workspace, document, io.BytesIO(content))
    conn.execute("""
        INSERT INTO edi.ingestion_jobs (id,workspace_id,document_id,version_id,format,security_class)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (job, workspace, document, version, format, security_class))
    return {"job_id": job, "document_id": document, "version_id": version}, True


def readable_job(conn, actor, job):
    return conn.execute("""
        SELECT j.id AS job_id,j.document_id,j.version_id,j.status,j.reason,j.attempts,j.format,j.security_class,
               COALESCE(j.ir->'observations', '[]'::jsonb) AS observations,
               COALESCE(j.ir->'warnings', '[]'::jsonb) AS warnings,
               CASE WHEN j.ir IS NOT NULL THEN jsonb_array_length(j.ir->'evidence') ELSE 0 END AS evidence_count
        FROM edi.ingestion_jobs j
        JOIN edi.versions v ON (v.workspace_id,v.document_id,v.id)=(j.workspace_id,j.document_id,j.version_id)
        JOIN edi.document_grants g ON (g.workspace_id,g.document_id)=(j.workspace_id,j.document_id)
        JOIN edi.members m ON (m.workspace_id,m.user_id)=(g.workspace_id,g.user_id)
        WHERE j.id=%s AND g.user_id=%s AND v.lifecycle='active'
    """, (job, actor)).fetchone()


def retry_job(conn, actor, job):
    return conn.execute("""
        UPDATE edi.ingestion_jobs j SET status='queued', reason=NULL
        FROM edi.versions v, edi.document_grants g, edi.members m
        WHERE j.id=%s AND j.status='failed' AND j.reason='parser_failed' AND j.attempts < %s
          AND v.id=j.version_id AND v.lifecycle='active'
          AND (g.workspace_id,g.document_id)=(j.workspace_id,j.document_id)
          AND (m.workspace_id,m.user_id)=(g.workspace_id,g.user_id)
          AND g.user_id=%s
        RETURNING j.workspace_id, j.document_id
    """, (job, MAX_ATTEMPTS, actor)).fetchone()


def claim(conn):
    conn.execute("""
        UPDATE edi.ingestion_jobs SET status='failed', reason='retry_exhausted', lease_token=NULL, lease_until=NULL
        WHERE status='running' AND lease_until <= now() AND attempts=%s
    """, (MAX_ATTEMPTS,))
    return conn.execute("""
        WITH next_job AS (
            SELECT j.id FROM edi.ingestion_jobs j JOIN edi.versions v ON v.id=j.version_id
            WHERE (j.status='queued' OR (j.status='running' AND j.lease_until <= now()))
              AND j.attempts < %s AND v.lifecycle='active'
            ORDER BY j.created_at FOR UPDATE OF j SKIP LOCKED LIMIT 1
        )
        UPDATE edi.ingestion_jobs j SET status='running', reason=NULL, attempts=j.attempts+1,
                                      lease_token=%s, lease_until=now()+interval '60 seconds'
        FROM next_job n, edi.versions v
        WHERE j.id=n.id AND v.id=j.version_id
        RETURNING j.*, v.sha256, v.size_bytes
    """, (MAX_ATTEMPTS, uuid4())).fetchone()


def parse_job(originals, job):
    content = originals.verified_bytes(job["workspace_id"], job["document_id"], job["version_id"],
                                       job["size_bytes"], job["sha256"])
    if content is None:
        return "failed", "source_integrity", None
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.edi.parse_worker", job["format"]],
            input=content, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=False,
        )
    except OSError:
        return "failed", "parser_failed", None
    except subprocess.TimeoutExpired:
        status = "queued" if job["attempts"] < MAX_ATTEMPTS else "failed"
        return status, "parser_timeout", None
    if result.returncode == 2:
        allowed_reasons = {
            "invalid_file", "structure_limit", "unsupported_csv_layout",
            "unsupported_active_content", "unsupported_encrypted_pdf",
        }
        reason = result.stdout.decode("ascii", errors="replace")
        if reason not in allowed_reasons:
            return "failed", "parser_failed", None
        return ("unsupported" if reason.startswith("unsupported_") else "failed"), reason, None
    if result.returncode != 0:
        return "failed", "parser_failed", None
    try:
        ir = DocumentIR.model_validate_json(result.stdout)
    except ValidationError:
        return "failed", "parser_invalid_artifact", None
    if not ir.evidence:
        return "unsupported", "scan_requires_ocr" if ir.scan_pages else "no_evidence", ir
    return "needs_metadata_review", "metadata_unverified", ir


def run_once(dsn: str, originals: Originals) -> bool:
    with connect(dsn) as conn:
        job = claim(conn)
    if job is None:
        return False
    status, reason, ir = parse_job(originals, job)
    with connect(dsn) as conn:
        conn.execute("""
            UPDATE edi.ingestion_jobs j SET status=%s, reason=%s, ir=%s, lease_token=NULL, lease_until=NULL
            FROM edi.versions v WHERE j.id=%s AND j.lease_token=%s AND j.status='running'
              AND v.id=j.version_id AND v.lifecycle='active'
        """, (status, reason, Jsonb(ir.model_dump(mode="json")) if ir else None, job["id"], job["lease_token"]))
    return True


if __name__ == "__main__":
    dsn = os.environ["EDI_RUNTIME_DSN"]
    storage = Originals(Path(os.environ["EDI_ORIGINALS"]))
    if "--once" in sys.argv:
        run_once(dsn, storage)
    else:
        while True:
            if not run_once(dsn, storage):
                time.sleep(1)
